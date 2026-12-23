import ActivityKit
import SwiftUI

struct SettingsView: View {
    var openWeb: (() -> Void)?          // nil: demo mode, or no monitor yet
    @EnvironmentObject var reg: Registration
    @Environment(\.horizontalSizeClass) private var sizeClass
    @AppStorage("KeepScreenOn") private var keepOn = false
    @AppStorage("NightMode") private var night = false
    @AppStorage("Sidebar") private var sidebar = true
    @Environment(\.dismiss) private var dismiss
    @State private var address = ""
    @StateObject private var finder = MonitorFinder()
    @State private var scanning = false

    var body: some View {
        let _ = Theme.night = night
        NavigationStack {
            Form {
                Group {
                Section {
                    Toggle(isOn: $night) { Two("Night mode", "Red on black, to keep your night vision") }
                    Toggle(isOn: $keepOn) { Two("Keep screen on", "While the app is open") }
                    if sizeClass == .regular {
                        Toggle("Show sidebar", isOn: $sidebar)
                    }
                    if let openWeb {
                        Button(action: openWeb) {
                            HStack {
                                Two("Open the web page", "Night reports, and the monitor's own settings")
                                Spacer()
                                Image(systemName: "chevron.right").font(.footnote.weight(.semibold)).foregroundStyle(Theme.muted)
                            }
                        }
                    }
                }
                MonitorSection(address: $address, finder: finder, scanning: $scanning, use: use)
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
                } header: {
                    Text("Alerts").foregroundStyle(Theme.muted)
                } footer: {
                    Text("A notification when a rig goes red (or amber), once each time. It stays in Notification Center until you clear it, and gets through Focus as Time Sensitive. The Live Activity on its own only lights the screen for a moment.").foregroundStyle(Theme.muted)
                }
                Section {
                    if !ActivityAuthorizationInfo().areActivitiesEnabled {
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
                } header: {
                    Text("Live Activity").foregroundStyle(Theme.muted)
                } footer: {
                    Text("The monitor starts it when the first rig is armed and ends it when every rig is finished. Start it here to watch all rigs at any time; one started here stays until you stop it.").foregroundStyle(Theme.muted)
                }
                Section {
                    Toggle("Demo mode", isOn: $reg.demo)
                } header: {
                    Text("Demo").foregroundStyle(Theme.muted)
                } footer: {
                    Text("Made-up rigs on the main screen, to try the app without a monitor. With demo mode on, Live Activity → Show a sample puts made-up rigs on the Lock Screen.").foregroundStyle(Theme.muted)
                }
                Section {
                    Link(destination: URL(string: "https://astroimagingtools.com/arm")!) {
                        Label("astroimagingtools.com/arm", systemImage: "safari").foregroundStyle(Theme.accent)
                    }
                } header: {
                    Text("The monitor").foregroundStyle(Theme.muted)
                } footer: {
                    Text("This app shows what the free Astro Rig Monitor sees. It runs on a Mac, Windows PC, Raspberry Pi or NAS on your network: download it, set up your rigs and how to reach it, and read the guides there.").foregroundStyle(Theme.muted)
                }
                }
                .listRowBackground(Theme.row)
                .listRowSeparatorTint(Theme.line)
            }
            .id(night)          // redraw every row in the new colours
            .foregroundStyle(Theme.text)
            .toggleStyle(Switch())
            .scrollContentBackground(.hidden)
            .background(Theme.bg)
            .tint(Theme.accent)
            .title("Settings")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .confirmationAction) { Button { if typedNew { save() }; dismiss() } label: { Text("Done").foregroundStyle(Theme.accent) } } }
            .onAppear { address = reg.monitor; finder.start() }
            .onDisappear { finder.stop() }
            .sheet(isPresented: $scanning) { QRScanSheet { use($0) } }
            .task { await reg.checkNotificationPermission() }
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
        save()
    }

    private func same(_ a: String, _ b: String) -> Bool {
        let t = { (s: String) in s.lowercased().trimmingCharacters(in: CharacterSet(charactersIn: "/ ")) }
        return t(a) == t(b)
    }

    /// Done registers only a newly typed address, not an untouched or empty one.
    private var typedNew: Bool {
        let a = address.trimmingCharacters(in: .whitespaces)
        return !a.isEmpty && !same(a, reg.monitor)
    }

    private func save() {
        let a = address.trimmingCharacters(in: .whitespaces)
        if !same(a, reg.monitor) { reg.lastOK = nil; reg.failed = false }   // a new monitor: not registered with it yet
        reg.monitor = a
        Task { await reg.registerNow() }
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
