// Hands the phone's Live Activity tokens to the monitor (POST /api/ios/register), and starts or
// stops an activity by hand. The monitor does the rest.

import ActivityKit
import Foundation
import UIKit
import UserNotifications
import WidgetKit

@MainActor
final class Registration: ObservableObject {
    static let shared = Registration()

    @Published var monitor: String {
        didSet { UserDefaults.standard.set(monitor, forKey: "Monitor"); shareWithWidgets() }
    }
    @Published var status = "Not registered yet"
    /// Last time the monitor took this device's registration; kept between launches.
    @Published var lastOK: Date? {
        didSet { UserDefaults.standard.set(lastOK, forKey: "LastOK") }
    }
    /// A registration is on its way, or the last one failed (the status says why).
    @Published var registering = false
    /// What happened when the Live Activity was started here (kept apart from the registration status).
    @Published var liveNote: String?
    @Published var failed = false
    @Published var running: [String] = []
    /// Ordinary notifications as well as the Live Activity: "off", "alert", or "warn" (WARN and ALERT).
    @Published var alerts: String {
        didSet { UserDefaults.standard.set(alerts, forKey: "Alerts") }
    }
    @Published var notificationsDenied = false
    /// Demo mode: made-up rigs on the main screen instead of a monitor's.
    @Published var demo: Bool {
        didSet { UserDefaults.standard.set(demo, forKey: "Demo"); shareWithWidgets() }
    }
    /// Kept between launches, so a later Register (or a new monitor address) still sends it.
    private var alertToken: String? {
        get { UserDefaults.standard.string(forKey: "AlertToken") }
        set { UserDefaults.standard.set(newValue, forKey: "AlertToken") }
    }

    private var startToken: String?
    private var observed = Set<String>()
    private var byHand: Set<String> {
        get { Set(UserDefaults.standard.stringArray(forKey: "ByHand") ?? []) }
        set { UserDefaults.standard.set(Array(newValue), forKey: "ByHand") }
    }
    private var started = false

    private init() {
        // Default from the build (Local.xcconfig ARM_MONITOR_URL), so a fresh install just works.
        let built = (Bundle.main.object(forInfoDictionaryKey: "ARMMonitorURL") as? String) ?? ""
        monitor = UserDefaults.standard.string(forKey: "Monitor") ?? built
        alerts = UserDefaults.standard.string(forKey: "Alerts") ?? "off"
        demo = UserDefaults.standard.bool(forKey: "Demo")
        lastOK = UserDefaults.standard.object(forKey: "LastOK") as? Date
        if lastOK != nil { status = "Registered with the monitor" }
        shareWithWidgets()      // also hands over the monitor chosen before there were widgets
    }

    /// The Home Screen widgets ask the monitor themselves; all they need from the app is which one.
    private func shareWithWidgets() {
        if AppShare.set(monitor: monitor, demo: demo) { WidgetCenter.shared.reloadAllTimelines() }
    }

    /// Reads the rigs, and the pictures the widgets on the Home Screen show, and keeps them for the widgets: they
    /// then have something recent even if iOS doesn't let them fetch it themselves. Finishes after the app has closed.
    func refreshWidgets() {
        guard !refreshing else { return }
        refreshing = true
        var hold = UIBackgroundTaskIdentifier.invalid
        let end = { [weak self] in
            self?.refreshing = false
            UIApplication.shared.endBackgroundTask(hold)
            hold = .invalid
        }
        let work = Task {
            let placed = (try? await WidgetCenter.shared.currentConfigurations()) ?? []
            if !placed.isEmpty {
                if case .news(let n) = await News.fetch(), !demo {
                    for w in placed where w.kind == "Pictures" && !Task.isCancelled {
                        let o = w.widgetConfigurationIntent(of: PictureOptions.self)
                        let sub = n.sub(for: o?.rigID), sky = n.sky(for: o?.cameraID, with: sub)
                        if w.family != .systemSmall || o?.small != .sky, let sub { _ = await PictureStore.get(sub, fetch: n.reached) }
                        if w.family != .systemSmall || o?.small == .sky, let sky { _ = await PictureStore.get(sky, fetch: n.reached) }
                    }
                }
                WidgetCenter.shared.reloadAllTimelines()
            }
            end()
        }
        // A slow monitor mustn't hold the app past the time iOS gives it.
        hold = UIApplication.shared.beginBackgroundTask(withName: "Widgets") { work.cancel(); end() }
    }
    private var refreshing = false

    var pageURL: URL? { AppShare.url(monitor) }

    /// Makes this the monitor and registers with it.
    func use(_ address: String) {
        let a = address.trimmingCharacters(in: .whitespaces)
        if !Self.same(a, monitor) { lastOK = nil; failed = false }   // a new monitor: not registered with it yet
        monitor = a
        Task { await registerNow() }
    }

    static func same(_ a: String, _ b: String) -> Bool {
        let t = { (s: String) in s.lowercased().trimmingCharacters(in: CharacterSet(charactersIn: "/ ")) }
        return t(a) == t(b)
    }

    var environment: String {
        #if DEBUG
        return "development"
        #else
        return "production"
        #endif
    }

    func startObserving() {
        guard !started else { return }
        started = true
        Task {
            for await data in Activity<RigActivityAttributes>.pushToStartTokenUpdates {
                startToken = data.hex
                await send(["start_token": data.hex])
            }
        }
        Task {
            for await act in Activity<RigActivityAttributes>.activityUpdates { watch(act) }
        }
        for act in Activity<RigActivityAttributes>.activities { watch(act) }
        refreshRunning()
        // Tell the monitor which activities really exist (a reinstall ends them without a word).
        let live = Activity<RigActivityAttributes>.activities.filter { $0.activityState == .active }.map(\.id)
        Task { await send(["active": live]) }
    }

    /// Called once the app has finished launching (too early in init: iOS then never answers).
    /// The notification address can change, so it's asked for at every launch.
    func refreshAlertToken() {
        if alerts != "off" { UIApplication.shared.registerForRemoteNotifications() }
    }

    /// Switches ordinary notifications on or off; asks iOS the first time.
    func setAlerts(_ level: String) async {
        alerts = level
        if level != "off" {
            let c = UNUserNotificationCenter.current()
            let ok = (try? await c.requestAuthorization(options: [.alert, .sound, .badge])) ?? false
            notificationsDenied = !ok
            if ok { UIApplication.shared.registerForRemoteNotifications() }
        }
        await send(["alerts": level])
    }

    func gotAlertToken(_ hex: String) async {
        alertToken = hex
        await send(["alert_token": hex, "alerts": alerts])
    }

    func checkNotificationPermission() async {
        let s = await UNUserNotificationCenter.current().notificationSettings()
        notificationsDenied = alerts != "off" && s.authorizationStatus == .denied
    }

    private func watch(_ act: Activity<RigActivityAttributes>) {
        guard observed.insert(act.id).inserted else { return }
        refreshRunning()
        Task {
            for await data in act.pushTokenUpdates {
                await send(["activity_id": act.id, "activity_token": data.hex, "by_hand": byHand.contains(act.id)])
            }
        }
        Task {
            for await st in act.activityStateUpdates where st == .ended || st == .dismissed {
                await send(["ended_activity": act.id])
                byHand.remove(act.id)
                refreshRunning()
            }
        }
    }

    private func refreshRunning() {
        running = Activity<RigActivityAttributes>.activities.filter { $0.activityState == .active }.map(\.id)
    }

    /// Registers again with everything the phone has (after changing the monitor's address).
    func registerNow() async {
        var body: [String: Any] = ["alerts": alerts]
        if let t = startToken { body["start_token"] = t }
        if let t = alertToken { body["alert_token"] = t }
        await send(body)
        for act in Activity<RigActivityAttributes>.activities {
            if let t = act.pushToken {
                await send(["activity_id": act.id, "activity_token": t.hex, "by_hand": byHand.contains(act.id)])
            }
        }
    }

    func startByHand(sample: Bool = false) {
        var empty = RigActivityAttributes.ContentState(rigs: [], worst: "idle", ts: Date().timeIntervalSince1970)
        if sample { empty = .sample }
        do {
            let act = try Activity.request(attributes: RigActivityAttributes(title: "Astro Rig Monitor"),
                                           content: .init(state: empty, staleDate: nil), pushType: .token)
            byHand.insert(act.id)
            watch(act)
            liveNote = sample ? "Sample started: lock the screen to see it" : "Started; the monitor fills it in within a few seconds"
        } catch {
            liveNote = "Couldn't start: \(error.localizedDescription)"
        }
    }

    func stopAll() async {
        for act in Activity<RigActivityAttributes>.activities {
            await act.end(nil, dismissalPolicy: .immediate)
        }
        refreshRunning()
    }

    private func send(_ extra: [String: Any]) async {
        guard let base = pageURL, let url = URL(string: "api/ios/register", relativeTo: base) else {
            status = "Not registered yet"      // nothing chosen yet: not a failure
            return
        }
        registering = true
        defer { registering = false }
        var body = extra
        body["device"] = UIDevice.current.identifierForVendor?.uuidString ?? "unknown"
        body["name"] = UIDevice.current.name
        body["env"] = environment
        var req = URLRequest(url: url)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.httpBody = try? JSONSerialization.data(withJSONObject: body)
        req.timeoutInterval = 10
        do {
            let (data, resp) = try await URLSession.shared.data(for: req)
            let code = (resp as? HTTPURLResponse)?.statusCode ?? 0
            if code == 200 {
                lastOK = Date()
                failed = false
                status = "Registered with the monitor"
            } else if code == 404 || code == 400 {
                failed = true
                status = "This monitor doesn't take app registrations: it needs version 0.3.8 or later with [ios] in its settings"
            } else {
                let text = String(data: data, encoding: .utf8) ?? ""
                failed = true
                status = "The monitor said \(code)" + (text.hasPrefix("{") ? ": \(text.prefix(120))" : "")
            }
        } catch {
            failed = true
            status = "Can't reach the monitor: \(error.localizedDescription)"
        }
    }
}

extension Data {
    var hex: String { map { String(format: "%02x", $0) }.joined() }
}
