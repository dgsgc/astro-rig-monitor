import ActivityKit
import SwiftUI

/// Settings: a short list, each line with its current value. The longer ones open a page of their own.
struct SettingsView: View {
    enum Page: Hashable { case monitor, alerts, live }

    var openWeb: (() -> Void)?          // nil: demo mode, or no monitor yet
    @EnvironmentObject var reg: Registration
    @Environment(\.horizontalSizeClass) private var sizeClass
    @AppStorage("KeepScreenOn") private var keepOn = false
    @AppStorage("NightMode") private var night = false
    @AppStorage("Sidebar") private var sidebar = true
    @Environment(\.dismiss) private var dismiss
    @State private var path: [Page]
    @State private var address = ""
    @StateObject private var finder = MonitorFinder()
    @State private var scanning = false

    init(openWeb: (() -> Void)?, start: Page? = nil) {
        self.openWeb = openWeb
        _path = State(initialValue: start.map { [$0] } ?? [])
    }

    var body: some View {
        let _ = Theme.night = night
        NavigationStack(path: $path) {
            list
                .navigationDestination(for: Page.self) { page in
                    switch page {
                    case .monitor: monitorPage
                    case .alerts: alertsPage
                    case .live: livePage
                    }
                }
        }
        .id(night)          // redraw every row in the new colours
        .tint(Theme.accent)
        .preferredColorScheme(.dark)
        .onAppear { address = reg.monitor; finder.start() }
        .onDisappear { finder.stop() }
        .onChange(of: path) { _, p in if p.isEmpty { address = reg.monitor } }    // Back without connecting
        .sheet(isPresented: $scanning) { QRScanSheet { use($0) } }
        .task { await reg.checkNotificationPermission() }
    }

    // MARK: the list

    private var list: some View {
        page("Settings") {
            Section {
                Toggle(isOn: $night) { Two("Night view", "Red on black, to keep your night vision") }
                Toggle(isOn: $keepOn) { Two("Keep screen on", "While the app is open") }
                if sizeClass == .regular {
                    Toggle("Show sidebar", isOn: $sidebar)
                }
            }
            Section {
                row("Monitor", monitorValue, warn: reg.failed) { path = [.monitor] }
                row("Alerts", alertsValue, warn: reg.notificationsDenied) { path = [.alerts] }
                row("Live Activity", liveValue, warn: !liveAllowed) { path = [.live] }
            }
            Section {
                if let openWeb { row("Night reports and web page", action: openWeb) }
                if reg.demo {
                    row("Leave the demo") { dismiss(); reg.demo = false }
                } else {
                    row("Try the demo") { dismiss(); reg.demo = true }
                }
                Link(destination: URL(string: "https://astroimagingtools.com/arm")!) {
                    HStack {
                        Text("Get the monitor and guides").foregroundStyle(Theme.text)
                        Spacer(minLength: 12)
                        Image(systemName: "arrow.up.right").font(.footnote.weight(.semibold)).foregroundStyle(Theme.muted)
                    }
                }
            }
        }
    }

    /// One line: its name, the current value and an arrow. (Not a NavigationLink, whose arrow stays grey at night.)
    private func row(_ title: String, _ value: String? = nil, warn: Bool = false, action: @escaping () -> Void) -> some View {
        Button(action: action) {
            HStack(spacing: 8) {
                Text(title).foregroundStyle(Theme.text).layoutPriority(1)
                Spacer(minLength: 12)
                if let value { Text(value).foregroundStyle(warn ? Theme.amber : Theme.muted).lineLimit(1).truncationMode(.middle) }
                Image(systemName: "chevron.right").font(.footnote.weight(.semibold)).foregroundStyle(Theme.muted)
            }
            .contentShape(Rectangle())
        }
    }

    private var monitorValue: String {
        if reg.pageURL == nil { return "Not chosen" }
        if reg.failed { return "Can’t reach it" }
        return finder.name(of: reg.monitor) ?? reg.pageURL?.host ?? "Chosen"
    }
    private var alertsValue: String {
        if reg.notificationsDenied { return "Not allowed" }
        return ["alert": "ALERT", "warn": "WARN and ALERT"][reg.alerts] ?? "Off"
    }
    private var liveAllowed: Bool { ActivityAuthorizationInfo().areActivitiesEnabled }
    private var liveValue: String { !liveAllowed ? "Not allowed" : reg.running.isEmpty ? "Not running" : "Running" }

    // MARK: the pages

    private var monitorPage: some View {
        page("Monitor") { MonitorSection(address: $address, finder: finder, scanning: $scanning, use: use) }
    }

    private var alertsPage: some View {
        page("Alerts") {
            Section {
                Toggle("Notify on ALERT", isOn: Binding(
                    get: { reg.alerts != "off" },
                    set: { on in Task { await reg.setAlerts(on ? "alert" : "off") } }))
                if reg.alerts != "off" {
                    Toggle("Also on WARN", isOn: Binding(
                        get: { reg.alerts == "warn" },
                        set: { on in Task { await reg.setAlerts(on ? "warn" : "alert") } }))
                }
                if reg.notificationsDenied {
                    Text("Notifications are off for this app: Settings → Rig Monitor → Notifications.")
                        .foregroundStyle(Theme.amber)
                }
            } footer: {
                Text("A notification when a rig goes red (or amber), once each time. It stays in Notification Center until you clear it, and gets through Focus as Time Sensitive.").foregroundStyle(Theme.muted)
            }
        }
    }

    private var livePage: some View {
        page("Live Activity") {
            Section {
                if !liveAllowed {
                    Text("Live Activities are off for this app: Settings → Rig Monitor → Live Activities.")
                        .foregroundStyle(Theme.amber)
                }
                if reg.running.isEmpty {
                    if reg.demo {
                        Button("Show a sample") { reg.startByHand(sample: true) }.foregroundStyle(Theme.accent)
                    } else {
                        Button("Start now") { reg.startByHand() }.foregroundStyle(Theme.accent)
                    }
                } else {
                    Button("Stop", role: .destructive) { Task { await reg.stopAll() } }.foregroundStyle(Theme.red)
                }
                if let note = reg.liveNote {
                    Text(note).font(.footnote).foregroundStyle(Theme.muted)
                }
            } footer: {
                Text(reg.demo ? "A sample puts made-up rigs on the Lock Screen."
                     : "The monitor starts it when the first rig is armed and ends it when every rig is finished. One started here shows all rigs, and stays until you stop it.")
                    .foregroundStyle(Theme.muted)
            }
        }
    }

    /// A page of settings in the app's colours, with Done at the top.
    private func page(_ title: String, @ViewBuilder _ content: () -> some View) -> some View {
        Form {
            Group { content() }
                .listRowBackground(Theme.row)
                .listRowSeparatorTint(Theme.line)
        }
        .foregroundStyle(Theme.text)
        .toggleStyle(Switch())
        .scrollContentBackground(.hidden)
        .background(Theme.bg)
        .title(title)
        .navigationBarTitleDisplayMode(.inline)
        .toolbar {
            ToolbarItem(placement: .topBarTrailing) {
                Button { if typedNew { reg.use(address) }; dismiss() } label: { Text("Done").fontWeight(.semibold).foregroundStyle(Theme.accent) }
            }.plain()
        }
    }

    /// A setting's name with a line about it underneath, as on the web page.
    private func Two(_ title: String, _ note: String) -> some View {
        VStack(alignment: .leading, spacing: 1) {
            Text(title)
            Text(note).font(.footnote).foregroundStyle(Theme.muted)
        }
    }

    private func use(_ a: String) {
        address = a
        reg.use(a)
    }

    /// Done registers only a newly typed address, not an untouched or empty one.
    private var typedNew: Bool {
        let a = address.trimmingCharacters(in: .whitespaces)
        return !a.isEmpty && !Registration.same(a, reg.monitor)
    }
}

/// The system's switch with a thumb that turns red at night too.
struct Switch: ToggleStyle {
    func makeBody(configuration c: Configuration) -> some View {
        Button { withAnimation(.snappy(duration: 0.2)) { c.isOn.toggle() } } label: {
            HStack {
                c.label
                Spacer(minLength: 12)
                Capsule().fill(c.isOn ? Theme.accent : Theme.grey).frame(width: 51, height: 31)
                    .overlay(alignment: c.isOn ? .trailing : .leading) {
                        Circle().fill(Theme.night ? Theme.redLt : .white).padding(2)
                    }
            }
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .accessibilityRepresentation { Toggle(isOn: c.$isOn) { c.label }.toggleStyle(.switch) }
    }
}
