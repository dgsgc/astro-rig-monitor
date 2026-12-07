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
                    if !ActivityAuthorizationInfo().areActivitiesEnabled {
                        Text("Live Activities are off for this app: Settings › Rig Monitor › Live Activities.")
                            .foregroundStyle(.orange)
                    }
                    if reg.running.isEmpty {
                        Button("Start now") { reg.startByHand() }
                        #if DEBUG
                        Button("Show a sample (test builds only)") { reg.startByHand(sample: true) }
                        #endif
                    } else {
                        Button("Stop", role: .destructive) { Task { await reg.stopAll() } }
                    }
                } header: {
                    Text("Live Activity")
                } footer: {
                    Text("The monitor starts it when the first rig is armed and ends it when every rig is finished. Start it here to watch all rigs at any time; one started here stays until you stop it.")
                }
            }
            .navigationTitle("Settings")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .confirmationAction) { Button("Done") { save(); dismiss() } } }
            .onAppear { address = reg.monitor }
        }
    }

    private func save() {
        reg.monitor = address.trimmingCharacters(in: .whitespaces)
        Task { await reg.registerNow() }
    }
}
