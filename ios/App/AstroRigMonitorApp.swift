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
        .commands { RigCommands() }
    }
}

struct ContentView: View {
    @EnvironmentObject var reg: Registration
    @StateObject private var feed = MonitorFeed()
    @Environment(\.scenePhase) private var phase
    @State private var showSettings = false
    @State private var showWeb = false
    @State private var webNext = false
    @AppStorage("KeepScreenOn") private var keepOn = false
    @AppStorage("NightMode") private var night = false

    @Environment(\.horizontalSizeClass) private var sizeClass
    @AppStorage("Sidebar") private var sidebar = true
    @State private var selection: String? = "all"
    @State private var path: [String] = []
    @State private var columns: NavigationSplitViewVisibility = .all

    private var useSidebar: Bool { sizeClass == .regular && sidebar && (reg.pageURL != nil || reg.demo) }

    var body: some View {
        let _ = follow(night)               // the colours below follow it
        Group {
            if useSidebar {     // iPad: the rigs in a sidebar, the dashboard or a rig beside it
                NavigationSplitView(columnVisibility: $columns) {
                    RigSidebar(selection: $selection)
                        .toolbar(removing: .sidebarToggle)      // our own, which turns red at night
                        .toolbar { ToolbarItem(placement: .topBarTrailing) { sidebarButton } }
                } detail: {
                    NavigationStack(path: $path) {
                        Group {
                            if let id = selection, id != "all" {
                                RigDetailView(id: id).id(id)
                            } else {
                                OverviewView(openSettings: { showSettings = true })
                                    .title("All Rigs")
                            }
                        }
                        .navigationDestination(for: String.self) { RigDetailView(id: $0) }
                        .navigationBarTitleDisplayMode(.inline)
                        .toolbar { toolbarItems }
                        .toolbarBackground(Theme.bg, for: .navigationBar)
                    }
                }
                .environment(\.selectRig) { id in path = []; selection = id }
                // sidebar shown in landscape, tucked away in portrait (the button at the top brings it back)
                .onGeometryChange(for: Bool.self) { $0.size.width > $0.size.height } action: { wide in
                    columns = wide ? .all : .detailOnly
                }
            } else {
                NavigationStack(path: $path) {
                    Group {
                        if reg.pageURL == nil && !reg.demo {
                            Welcome(openSettings: { showSettings = true }, tryDemo: { reg.demo = true })
                        } else {
                            OverviewView(openSettings: { showSettings = true })
                        }
                    }
                    .navigationDestination(for: String.self) { RigDetailView(id: $0) }
                    .navigationTitle("Rig Monitor")         // the Back button's name; the bar shows the brand
                    .navigationBarTitleDisplayMode(.inline)
                    .toolbar { ToolbarItem(placement: .principal) { Color.clear.frame(width: 1, height: 1).accessibilityHidden(true) } }
                    .toolbar { toolbarItems }
                    .toolbarBackground(Theme.bg, for: .navigationBar)
                }
            }
        }
        .id(night)          // redraw everything in the other colours; the open rig is kept here
        .sheet(isPresented: $showSettings) {
            SettingsView(openWeb: reg.demo || reg.pageURL == nil ? nil : { showSettings = false; webNext = true })
                .environmentObject(reg)
                .presentationSizing(.page)      // on iPad, tall enough to show every section without scrolling
        }
        .onChange(of: showSettings) { _, open in    // one sheet at a time: the web page after Settings has gone
            if !open, webNext { webNext = false; showWeb = true }
        }
        .sheet(isPresented: $showWeb) { WebSheet(url: reg.pageURL) }
        .onReceive(NotificationCenter.default.publisher(for: .armRefresh)) { _ in connect() }
        .onReceive(NotificationCenter.default.publisher(for: .armSettings)) { _ in showSettings = true }
        .onReceive(NotificationCenter.default.publisher(for: .armShowRig)) { note in
            guard let i = note.object as? Int else { return }
            let id = i == 0 ? nil : (i <= feed.rigs.count ? feed.rigs[i - 1].id : nil)
            if i > 0 && id == nil { return }
            if useSidebar { path = []; selection = id ?? "all" } else { path = id.map { [$0] } ?? [] }
        }
        .environmentObject(feed)
        .tint(Theme.accent)
        .preferredColorScheme(.dark)
        .onAppear { connect() }
        .onChange(of: reg.monitor) { connect() }
        .onChange(of: reg.demo) { connect() }
        .onChange(of: phase) { _, p in
            if p == .active { connect() } else if p == .background { feed.stop() }
        }
        .onChange(of: keepOn) { _, on in UIApplication.shared.isIdleTimerDisabled = on }
        .task { UIApplication.shared.isIdleTimerDisabled = keepOn }
    }

    private func follow(_ night: Bool) {
        Theme.night = night
        // the Back arrow ignores the tint, so it gets a picture in the right colour
        let bar = UINavigationBarAppearance()
        let arrow = UIImage(systemName: "chevron.backward", withConfiguration: UIImage.SymbolConfiguration(pointSize: 17, weight: .semibold))?
            .withTintColor(UIColor(Theme.text), renderingMode: .alwaysOriginal)
        bar.setBackIndicatorImage(arrow, transitionMaskImage: arrow)
        UINavigationBar.appearance().standardAppearance = bar
    }

    private func connect() {
        feed.start(url: reg.pageURL, demo: reg.demo)
    }

    /// iPad with the sidebar closed on a rig page: a way back to all rigs, like the Apple TV's button
    /// (the sidebar button alone wasn't obvious). With the sidebar open, All Rigs is already on screen.
    private var showAllRigsButton: Bool {
        useSidebar && columns == .detailOnly && path.isEmpty && (selection ?? "all") != "all"
    }

    private var sidebarButton: some View {
        Button { withAnimation { columns = columns == .detailOnly ? .all : .detailOnly } } label: {
            Image(systemName: "sidebar.left").foregroundStyle(Theme.text2)
        }
        .accessibilityLabel(columns == .detailOnly ? "Show sidebar" : "Hide sidebar")
    }

    @ToolbarContentBuilder private var toolbarItems: some ToolbarContent {
        if useSidebar && columns == .detailOnly { ToolbarItem(placement: .topBarLeading) { sidebarButton } }
        if showAllRigsButton {
            ToolbarItem(placement: .topBarLeading) {
                // Image + Text rather than a Label: toolbars show a Label's icon only, and the words matter here
                Button { selection = "all" } label: {
                    HStack(spacing: 4) { Image(systemName: "chevron.left"); Text("All Rigs") }.foregroundStyle(Theme.text)
                }
                .accessibilityLabel("All Rigs")
            }
        }
        if !useSidebar { brand }        // iPad: the sidebar has the name
        ToolbarItem(placement: .topBarTrailing) {
            LinkDot(link: feed.isDemo && !feed.showsDemo ? .live : feed.link, demo: feed.showsDemo, compact: sizeClass != .regular)
        }
        ToolbarItem(placement: .topBarTrailing) {
            Button { showSettings = true } label: { SettingsIcon() }
                .accessibilityLabel("Settings")
        }
    }

    /// The icon and name in the tool's green, as at the top of the web page.
    @ToolbarContentBuilder private var brand: some ToolbarContent {
        if #available(iOS 26.0, *) {
            ToolbarItem(placement: .topBarLeading) { Brand() }.sharedBackgroundVisibility(.hidden)
        } else {
            ToolbarItem(placement: .topBarLeading) { Brand() }
        }
    }
}

struct Brand: View {
    var body: some View {
        HStack(spacing: 9) {
            AppMark(size: 23, color: Theme.accent)
            Text("Astro Rig Monitor").font(.system(size: 17, weight: .bold)).foregroundStyle(Theme.accent).fixedSize()
        }
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("Astro Rig Monitor")
        .accessibilityAddTraits(.isHeader)
    }
}

/// The tools' Settings icon: two sliders (24-unit grid).
struct SettingsIcon: View {
    var body: some View {
        Canvas { ctx, sz in
            let k = sz.width / 24
            var p = Path()
            for (x1, x2, y) in [(4.0, 13.0, 7.0), (17, 20, 7), (4, 7, 17), (11, 20, 17)] {
                p.move(to: CGPoint(x: x1 * k, y: y * k)); p.addLine(to: CGPoint(x: x2 * k, y: y * k))
            }
            for (x, y) in [(15.0, 7.0), (9, 17)] {
                p.addEllipse(in: CGRect(x: (x - 2.2) * k, y: (y - 2.2) * k, width: 4.4 * k, height: 4.4 * k))
            }
            ctx.stroke(p, with: .color(Theme.text2), style: StrokeStyle(lineWidth: 2 * k, lineCap: .round))
        }
        .frame(width: 24, height: 24)
    }
}

extension View {
    /// An inline title in the app's own colour, so it turns red at night too.
    func title(_ t: String) -> some View {
        navigationTitle(t).toolbar {
            ToolbarItem(placement: .principal) { Text(t).font(.headline).foregroundStyle(Theme.text).lineLimit(1) }
        }
    }
}

/// The connection to the monitor: a dot and a word, and a tap explains what it means.
struct LinkDot: View {
    var link: MonitorFeed.Link
    var demo: Bool
    var compact = false         // phones: just the dot while all's well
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
                Circle().fill(l.color).frame(width: 9, height: 9)
                if !(compact && l.word == "Live") {
                    Text(l.word).font(.footnote.weight(.semibold)).foregroundStyle(Theme.text2).fixedSize()
                }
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
            Text("Your guiding at a glance, with alerts when it goes wrong. It needs the free Astro Rig Monitor running on your Mac, PC, Raspberry Pi or NAS.")
                .multilineTextAlignment(.center).foregroundStyle(Theme.text2)
            Button("Connect to my monitor", action: openSettings).buttonStyle(MainButton())
            Button("Try the demo", action: tryDemo).foregroundStyle(Theme.text2)
            Link("No monitor yet? It's free: astroimagingtools.com/arm", destination: URL(string: "https://astroimagingtools.com/arm")!)
                .font(.footnote).foregroundStyle(Theme.muted).padding(.top, 8)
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
            .title("Web page")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .topBarLeading) {
                    Button { reload += 1 } label: { Image(systemName: "arrow.clockwise").foregroundStyle(Theme.text2) }
                }
                ToolbarItem(placement: .confirmationAction) { Button { dismiss() } label: { Text("Done").foregroundStyle(Theme.accent) } }
            }
        }
        .preferredColorScheme(.dark)
    }
}
