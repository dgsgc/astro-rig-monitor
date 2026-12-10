import ActivityKit
import SwiftUI

struct SettingsView: View {
    @EnvironmentObject var reg: Registration
    @Environment(\.dismiss) private var dismiss
    @State private var address = ""
    @StateObject private var finder = MonitorFinder()
    @State private var scanning = false

    var body: some View {
        NavigationStack {
            Form {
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
                            .foregroundStyle(.orange)
                    }
                } header: {
                    Text("Alerts")
                } footer: {
                    Text("A notification when a rig goes red (or amber), once each time. It stays in Notification Center until you clear it, and gets through Focus as Time Sensitive. The Live Activity on its own only lights the screen for a moment.")
                }
                Section {
                    if !ActivityAuthorizationInfo().areActivitiesEnabled {
                        Text("Live Activities are off for this app: Settings → Rig Monitor → Live Activities.")
                            .foregroundStyle(.orange)
                    }
                    if reg.running.isEmpty {
                        if reg.demo {
                            Button("Show a sample") { reg.startByHand(sample: true) }
                        } else {
                            Button("Start now") { reg.startByHand() }
                        }
                    } else {
                        Button("Stop", role: .destructive) { Task { await reg.stopAll() } }
                    }
                    if let note = reg.liveNote {
                        Text(note).font(.footnote).foregroundStyle(Theme.muted)
                    }
                } header: {
                    Text("Live Activity")
                } footer: {
                    Text("The monitor starts it when the first rig is armed and ends it when every rig is finished. Start it here to watch all rigs at any time; one started here stays until you stop it.")
                }
                Section {
                    Toggle("Demo mode", isOn: $reg.demo)
                } header: {
                    Text("Demo")
                } footer: {
                    Text("Made-up rigs on the main screen, to try the app without a monitor. With demo mode on, Live Activity → Show a sample puts made-up rigs on the Lock Screen.")
                }
                Section {
                    Link(destination: URL(string: "https://astroimagingtools.com/arm")!) {
                        Label("astroimagingtools.com/arm", systemImage: "safari")
                    }
                } header: {
                    Text("The monitor")
                } footer: {
                    Text("This app shows what the free Astro Rig Monitor sees. It runs on a Mac, Windows PC, Raspberry Pi or NAS on your network: download it, set up your rigs and how to reach it, and read the guides there.")
                }
            }
            .tint(Theme.green)
            .navigationTitle("Settings")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .confirmationAction) { Button("Done") { if typedNew { save() }; dismiss() } } }
            .onAppear { address = reg.monitor; finder.start() }
            .onDisappear { finder.stop() }
            .sheet(isPresented: $scanning) { QRScanSheet { use($0) } }
            .task { await reg.checkNotificationPermission() }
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
