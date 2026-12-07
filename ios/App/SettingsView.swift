import ActivityKit
import SwiftUI

struct SettingsView: View {
    @EnvironmentObject var reg: Registration
    @Environment(\.dismiss) private var dismiss
    @State private var address = ""

    var body: some View {
        NavigationStack {
            Form {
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
            .navigationTitle("Settings")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .confirmationAction) { Button("Done") { save(); dismiss() } } }
            .onAppear { address = reg.monitor }
            .task { await reg.checkNotificationPermission() }
        }
    }

    private func save() {
        reg.monitor = address.trimmingCharacters(in: .whitespaces)
        Task { await reg.registerNow() }
    }
}
