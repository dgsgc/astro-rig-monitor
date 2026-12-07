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
                Section {
                    ForEach(finder.found) { m in
                        Button { use(m.url.absoluteString) } label: {
                            HStack {
                                VStack(alignment: .leading, spacing: 2) {
                                    Text(m.name).foregroundStyle(Theme.text)
                                    Text(m.url.absoluteString).font(.caption).foregroundStyle(Theme.muted)
                                }
                                Spacer()
                                if same(m.url.absoluteString, reg.monitor) {
                                    Image(systemName: "checkmark").foregroundStyle(Theme.green)
                                }
                            }
                        }
                    }
                    if finder.found.isEmpty {
                        if let p = finder.problem {
                            Text(p).font(.footnote).foregroundStyle(.orange)
                        } else {
                            HStack(spacing: 8) {
                                ProgressView()
                                Text("Looking on this network…").foregroundStyle(.secondary)
                            }
                        }
                    }
                    Button { scanning = true } label: { Label("Scan the QR code", systemImage: "qrcode.viewfinder").foregroundStyle(Theme.green) }
                } header: {
                    Text("Find your monitor")
                } footer: {
                    Text("Monitors on this WiFi show up here (monitor 0.3.10 or later). Or scan the code from the monitor's menu: Open on Phone. Or type the address below.")
                }
                Section {
                    TextField("http://192.168.1.10:8080", text: $address)
                        .keyboardType(.URL).textInputAutocapitalization(.never).autocorrectionDisabled()
                        .onSubmit(save)
                } header: {
                    Text("Monitor")
                } footer: {
                    Text("The address of your monitor's web page, on your home network or Tailscale. Registering needs that network once; after that the Live Activity updates anywhere.")
                }
                Section {
                    Button("Register with the monitor") { save() }
                    LabeledContent("Status", value: reg.status)
                    if let t = reg.lastOK {
                        LabeledContent("Last registered", value: t.formatted(date: .abbreviated, time: .shortened))
                    }
                }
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
                        Text("Notifications are off for this app: Settings › Rig Monitor › Notifications.")
                            .foregroundStyle(.orange)
                    }
                } header: {
                    Text("Alerts")
                } footer: {
                    Text("A notification when a rig goes red (or amber), once each time. It stays in Notification Center until you clear it, and gets through Focus as Time Sensitive. The Live Activity on its own only lights the screen for a moment.")
                }
                Section {
                    if !ActivityAuthorizationInfo().areActivitiesEnabled {
                        Text("Live Activities are off for this app: Settings › Rig Monitor › Live Activities.")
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
                    Text("Made-up rigs on the main screen, to try the app without a monitor. With demo mode on, Live Activity › Show a sample puts made-up rigs on the Lock Screen.")
                }
            }
            .tint(Theme.green)
            .navigationTitle("Settings")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .confirmationAction) { Button("Done") { save(); dismiss() } } }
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

    private func save() {
        reg.monitor = address.trimmingCharacters(in: .whitespaces)
        Task { await reg.registerNow() }
    }
}
