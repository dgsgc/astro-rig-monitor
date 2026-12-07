// Astro Rig Monitor for iPhone: the monitor's web page, plus a Live Activity that the monitor
// starts and updates itself through Apple's push service (arm/live.py).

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
    @State private var showSettings = false
    @State private var reload = 0

    var body: some View {
        NavigationStack {
            Group {
                if let url = reg.pageURL {
                    MonitorWebView(url: url, reload: reload).ignoresSafeArea(edges: .bottom)
                } else {
                    ContentUnavailableView("No monitor set", systemImage: "scope",
                                           description: Text("Add your monitor's address in Settings."))
                }
            }
            .navigationTitle("Rig Monitor")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .topBarLeading) {
                    Button { reload += 1 } label: { Image(systemName: "arrow.clockwise") }
                }
                ToolbarItem(placement: .topBarTrailing) {
                    Button { showSettings = true } label: { Image(systemName: "gearshape") }
                }
            }
            .sheet(isPresented: $showSettings) { SettingsView().environmentObject(reg) }
            .onAppear { if reg.pageURL == nil { showSettings = true } }
        }
        .preferredColorScheme(.dark)
    }
}
