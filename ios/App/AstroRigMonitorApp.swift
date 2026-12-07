// Astro Rig Monitor for iPhone: native screens fed by the monitor's live feed (/events), the
// monitor's web page one tap away, and a Live Activity that the monitor starts and updates itself
// through Apple's push service (arm/live.py).

import SwiftUI
import UserNotifications

/// Receives the address for ordinary notifications (Settings › Alerts), and shows them while the
/// app is open too.
final class AppDelegate: NSObject, UIApplicationDelegate, UNUserNotificationCenterDelegate {
    func application(_ app: UIApplication,
                     didFinishLaunchingWithOptions opts: [UIApplication.LaunchOptionsKey: Any]? = nil) -> Bool {
        UNUserNotificationCenter.current().delegate = self
        Task { @MainActor in Registration.shared.refreshAlertToken() }
        return true
    }

    func application(_ app: UIApplication, didRegisterForRemoteNotificationsWithDeviceToken token: Data) {
        Task { @MainActor in await Registration.shared.gotAlertToken(token.hex) }
    }

    func application(_ app: UIApplication, didFailToRegisterForRemoteNotificationsWithError error: Error) {
        Task { @MainActor in Registration.shared.status = "Notifications: \(error.localizedDescription)" }
    }

    func userNotificationCenter(_ c: UNUserNotificationCenter, willPresent n: UNNotification) async
        -> UNNotificationPresentationOptions { [.banner, .list, .sound] }
}

@main
struct AstroRigMonitorApp: App {
    @UIApplicationDelegateAdaptor(AppDelegate.self) private var delegate
    @StateObject private var reg = Registration.shared

    init() {
        // Also runs when iOS wakes the app in the background because the monitor started an
        // activity: that's when the new activity's token has to reach the monitor.
        Registration.shared.startObserving()
    }

    var body: some Scene {
        WindowGroup {
            ContentView()
                .environmentObject(reg)
                .onOpenURL { _ in }          // astrorigmonitor://open from the Live Activity
        }
    }
}

struct ContentView: View {
    @EnvironmentObject var reg: Registration
    @StateObject private var feed = MonitorFeed()
    @Environment(\.scenePhase) private var phase
    @State private var showSettings = false
    @State private var showWeb = false
    @AppStorage("KeepScreenOn") private var keepOn = false
    @AppStorage("NightMode") private var night = false

    var body: some View {
        NavigationStack {
            Group {
                if reg.pageURL == nil && !reg.demo {
                    Welcome(openSettings: { showSettings = true }, tryDemo: { reg.demo = true })
                } else {
                    OverviewView(openSettings: { showSettings = true }, openWeb: { showWeb = true })
                }
            }
            .navigationDestination(for: String.self) { RigDetailView(id: $0) }
            .navigationTitle("Rig Monitor")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .topBarLeading) { LinkDot(link: feed.link) }
                ToolbarItem(placement: .topBarTrailing) {
                    Menu {
                        Toggle(isOn: $keepOn) { Label("Keep screen on", systemImage: "iphone") }
                        Toggle(isOn: $night) { Label("Night mode", systemImage: "moon") }
                        if !reg.demo, reg.pageURL != nil {
                            Button { showWeb = true } label: { Label("Open the web page", systemImage: "safari") }
                        }
                        Button { showSettings = true } label: { Label("Settings", systemImage: "gearshape") }
                    } label: {
                        Image(systemName: "ellipsis.circle")
                    }
                    .accessibilityLabel("More")
                }
            }
            .toolbarBackground(Theme.bg, for: .navigationBar)
            .sheet(isPresented: $showSettings) { SettingsView().environmentObject(reg) }
            .sheet(isPresented: $showWeb) { WebSheet(url: reg.pageURL) }
        }
        .environmentObject(feed)
        .tint(Theme.green)
        .preferredColorScheme(.dark)
        // Night mode: everything in dim red, to keep dark-adapted eyes.
        .grayscale(night ? 1 : 0)
        .colorMultiply(night ? Color(red: 1, green: 0.28, blue: 0.22) : .white)
        .onAppear { connect() }
        .onChange(of: reg.monitor) { connect() }
        .onChange(of: reg.demo) { connect() }
        .onChange(of: phase) { _, p in
            if p == .active { connect() } else if p == .background { feed.stop() }
        }
        .onChange(of: keepOn) { _, on in UIApplication.shared.isIdleTimerDisabled = on }
        .task { UIApplication.shared.isIdleTimerDisabled = keepOn }
    }

    private func connect() {
        feed.start(url: reg.pageURL, demo: reg.demo)
    }
}

/// Green when the monitor's feed is live, amber while connecting, red when it can't be reached.
struct LinkDot: View {
    var link: MonitorFeed.Link
    var body: some View {
        let (c, label): (Color, String) = switch link {
        case .live: (Theme.green, "Connected")
        case .connecting: (Theme.amber, "Connecting")
        case .failed: (Theme.red, "Not connected")
        case .off: (Theme.grey, "Off")
        }
        HStack(spacing: 6) {
            AppMark(size: 20)
            Circle().fill(c).frame(width: 8, height: 8)
        }
        .accessibilityElement()
        .accessibilityLabel(label)
    }
}

struct Welcome: View {
    var openSettings: () -> Void
    var tryDemo: () -> Void
    var body: some View {
        VStack(spacing: 18) {
            AppBadge(size: 72)
            Text("Astro Rig Monitor").font(.title2.weight(.bold)).foregroundStyle(Theme.text)
            Text("Your guiding at a glance, with alerts when it goes wrong. Connect to the Astro Rig Monitor running on your Mac, PC or Raspberry Pi.")
                .multilineTextAlignment(.center).foregroundStyle(Theme.text2)
            Button("Connect to my monitor", action: openSettings).buttonStyle(.borderedProminent).tint(Theme.green)
            Button("Try the demo", action: tryDemo).foregroundStyle(Theme.text2)
        }
        .padding(28)
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .background(Theme.bg)
    }
}

/// The monitor's own web page (night reports, mosaic progress, settings), one tap away.
struct WebSheet: View {
    var url: URL?
    @Environment(\.dismiss) private var dismiss
    @State private var reload = 0
    var body: some View {
        NavigationStack {
            Group {
                if let url { MonitorWebView(url: url, reload: reload).ignoresSafeArea(edges: .bottom) }
            }
            .navigationTitle("Web page")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .topBarLeading) {
                    Button { reload += 1 } label: { Image(systemName: "arrow.clockwise") }
                }
                ToolbarItem(placement: .confirmationAction) { Button("Done") { dismiss() } }
            }
        }
        .preferredColorScheme(.dark)
    }
}
