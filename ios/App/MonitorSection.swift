// Settings → Monitor: which monitor this device uses, and whether it's registered with it.
//
// Two states. With a monitor chosen: one card saying which monitor and how registering went, with
// Register again and Change monitor. Without one (or while changing): the monitors found on this WiFi,
// each with a Use button, then the QR code and a typed address. Choosing one registers straight away,
// so there's no separate step to miss.

import SwiftUI

struct MonitorSection: View {
    @EnvironmentObject var reg: Registration
    @Binding var address: String
    @ObservedObject var finder: MonitorFinder
    @Binding var scanning: Bool
    var use: (String) -> Void
    @State private var changing = false
    @FocusState private var typing: Bool

    private var chosen: Bool { !reg.monitor.trimmingCharacters(in: .whitespaces).isEmpty }

    var body: some View {
        if chosen && !changing {
            current
        } else {
            choose
        }
    }

    // MARK: a monitor is chosen

    private var current: some View {
        Section {
            HStack(alignment: .top, spacing: 12) {
                stateIcon.frame(width: 26, height: 26)
                VStack(alignment: .leading, spacing: 3) {
                    Text(displayName).font(.body.weight(.semibold)).foregroundStyle(Theme.text)
                    Text(shown(reg.monitor)).font(.caption).foregroundStyle(Theme.muted)
                    Text(stateText).font(.footnote).foregroundStyle(stateColor)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
            .padding(.vertical, 4)
            .accessibilityElement(children: .combine)
            Button { Task { await reg.registerNow() } } label: {
                GreenLabel(reg.failed ? "Try again" : "Register again", icon: "arrow.clockwise")
            }
            .disabled(reg.registering)
            Button { withAnimation { changing = true } } label: {
                GreenLabel("Change monitor", icon: "arrow.left.arrow.right")
            }
        } header: {
            Text("Monitor")
        } footer: {
            Text(verbatim: "Registering needs your home network (or Tailscale) once. After that, the Live Activity and alerts update anywhere.")
        }
    }

    @ViewBuilder private var stateIcon: some View {
        if reg.registering {
            ProgressView()
        } else if reg.failed {
            Image(systemName: "exclamationmark.triangle.fill").font(.title3).foregroundStyle(.orange)
        } else if reg.lastOK != nil {
            Image(systemName: "checkmark.circle.fill").font(.title3).foregroundStyle(Theme.green)
        } else {
            Image(systemName: "circle.dashed").font(.title3).foregroundStyle(Theme.muted)
        }
    }

    private var stateText: String {
        if reg.registering { return "Registering…" }
        if reg.failed { return reg.status }
        if let t = reg.lastOK { return "Registered " + t.formatted(.relative(presentation: .named)) }
        return "Not registered yet"
    }

    private var stateColor: Color {
        if reg.failed { return .orange }
        if reg.lastOK != nil && !reg.registering { return Theme.green }
        return Theme.muted
    }

    /// The name the monitor announces, when it's one found on this WiFi; else its host.
    private var displayName: String {
        if let m = finder.found.first(where: { same($0.url.absoluteString, reg.monitor) }) { return m.name }
        let url = URL(string: reg.monitor.contains("://") ? reg.monitor : "http://" + reg.monitor)
        return url?.host.map { "Monitor at \($0)" } ?? "Your monitor"
    }

    // MARK: choosing a monitor

    private var choose: some View {
        Section {
            ForEach(finder.found) { m in
                Button { pick(m.url.absoluteString) } label: {
                    HStack(spacing: 12) {
                        Image(systemName: "desktopcomputer").foregroundStyle(Theme.green).frame(width: 26)
                        VStack(alignment: .leading, spacing: 2) {
                            Text(m.name).foregroundStyle(Theme.text)
                            Text(shown(m.url.absoluteString)).font(.caption).foregroundStyle(Theme.muted)
                        }
                        Spacer(minLength: 8)
                        Text("Use").font(.subheadline.weight(.semibold))
                            .padding(.horizontal, 14).padding(.vertical, 6)
                            .background(Capsule().fill(Theme.green))
                            .foregroundStyle(.black)
                    }
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .accessibilityLabel("Use \(m.name)")
            }
            if finder.found.isEmpty {
                if let p = finder.problem {
                    Text(p).font(.footnote).foregroundStyle(.orange)
                } else {
                    HStack(spacing: 10) {
                        ProgressView()
                        Text("Looking on this WiFi…").foregroundStyle(.secondary)
                    }
                }
            }
            Button { scanning = true } label: {
                GreenLabel("Scan the QR code", icon: "qrcode.viewfinder")
            }
            HStack(spacing: 10) {
                TextField("Or type its address", text: $address)
                    .keyboardType(.URL).textInputAutocapitalization(.never).autocorrectionDisabled()
                    .focused($typing)
                    .submitLabel(.go)
                    .onSubmit { if canConnect { pick(address) } }
                Button("Connect") { pick(address) }
                    .buttonStyle(.borderless)
                    .font(.subheadline.weight(.semibold))
                    .disabled(!canConnect)
            }
            .alignmentGuide(.listRowSeparatorLeading) { d in d[.leading] }   // not just under Connect
            if changing {
                Button(role: .cancel) {
                    address = reg.monitor
                    withAnimation { changing = false }
                } label: {
                    Label("Keep \(displayName)", systemImage: "arrow.uturn.backward")
                        .foregroundStyle(Theme.text2)
                }
            }
        } header: {
            Text(changing ? "Change monitor" : "Choose your monitor")
        } footer: {
            Text(verbatim: "Monitors on this WiFi show up here (monitor 0.3.10 or later): tap Use. Or scan the code from the monitor's menu (Open on Phone), or type its web page address, e.g. http://192.168.1.10:8080.")
        }
    }

    private var canConnect: Bool { !address.trimmingCharacters(in: .whitespaces).isEmpty }

    private func pick(_ a: String) {
        typing = false
        use(a)
        withAnimation { changing = false }
    }

    private func shown(_ s: String) -> String {
        var t = s
        if t.hasSuffix("/") { t.removeLast() }
        return t
    }

    private func same(_ a: String, _ b: String) -> Bool {
        let t = { (s: String) in s.lowercased().trimmingCharacters(in: CharacterSet(charactersIn: "/ ")) }
        return t(a) == t(b)
    }
}

/// A button label whose icon stays the app's green (a List row otherwise tints it blue at times).
private struct GreenLabel: View {
    var title: String
    var icon: String
    init(_ title: String, icon: String) { self.title = title; self.icon = icon }
    var body: some View {
        Label {
            Text(title).foregroundStyle(Theme.green)
        } icon: {
            Image(systemName: icon).foregroundStyle(Theme.green)
        }
    }
}
