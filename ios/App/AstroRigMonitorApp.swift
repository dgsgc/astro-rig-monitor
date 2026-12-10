// Astro Rig Monitor for iPhone: native screens fed by the monitor's live feed (/events), the
// monitor's web page one tap away, and a Live Activity that the monitor starts and updates itself
// through Apple's push service (arm/live.py).

import SwiftUI
import UserNotifications

/// Receives the address for ordinary notifications (Settings → Alerts), and shows them while the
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
                    OverviewView(openSettings: { showSettings = true })
                }
            }
            .navigationDestination(for: String.self) { RigDetailView(id: $0) }
            .navigationTitle("Rig Monitor")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .topBarLeading) { LinkDot(link: feed.isDemo && !feed.showsDemo ? .live : feed.link, demo: feed.showsDemo) }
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
            .sheet(isPresented: $showSettings) {
                SettingsView().environmentObject(reg)
                    .presentationSizing(.page)      // on iPad, tall enough to show every section without scrolling
            }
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

/// The connection to the monitor: a dot and a word, and a tap explains what it means.
struct LinkDot: View {
    var link: MonitorFeed.Link
    var demo: Bool
    @State private var explain = false

    private var look: (color: Color, word: String, about: String) {
        if demo {
            return (Theme.grey, "Demo", "Demo mode: the rigs are made up. Turn it off in Settings → Demo to see your own.")
        }
        switch link {
        case .live:
            return (Theme.green, "Live", "Connected to your monitor. The figures update with every guide frame.")
        case .connecting:
            return (Theme.amber, "Connecting", "Reaching your monitor. This happens after the phone has been asleep or the connection dropped.")
        case .failed(let why):
            return (Theme.red, "Offline", "\(why). The figures here have stopped, but the Live Activity and alerts still arrive: the monitor sends them through Apple. At home, check the monitor is running; away, use Tailscale to see the figures.")
        case .off:
            return (Theme.grey, "Not set up", "Add your monitor's address in Settings.")
        }
    }

    var body: some View {
        let l = look
        Button { explain = true } label: {
            HStack(spacing: 6) {
                AppMark(size: 18)
                Circle().fill(l.color).frame(width: 8, height: 8)
                Text(l.word).font(.footnote.weight(.semibold)).foregroundStyle(Theme.text2)
            }
            .padding(.horizontal, 4)
        }
        .accessibilityLabel("Connection: \(l.word)")
        .accessibilityHint("Explains what it means")
        .popover(isPresented: $explain) {
            VStack(alignment: .leading, spacing: 8) {
                HStack(spacing: 8) {
                    Circle().fill(l.color).frame(width: 10, height: 10)
                    Text(l.word).font(.headline)
                }
                Text(l.about).font(.subheadline).foregroundStyle(Theme.text2)
                    .fixedSize(horizontal: false, vertical: true)
            }
            .padding(16)
            .frame(width: 290, alignment: .leading)
            .presentationCompactAdaptation(.popover)
            .preferredColorScheme(.dark)
        }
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
