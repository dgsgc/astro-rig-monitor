// The first screen, before a monitor is chosen: it looks for one by itself, with the same layout and
// buttons as the Solar Finder and Star Tracker apps. One monitor on this Wi-Fi opens straight away.

import SwiftUI

struct FirstScreen: View {
    @EnvironmentObject var reg: Registration
    var paused: Bool                        // Settings is open: a monitor may be being chosen there
    @StateObject private var finder = MonitorFinder()
    @State private var waited = false       // searched long enough to say none was found
    @State private var attempt = 0
    @State private var typing = false
    @State private var scanning = false

    private var busy: Bool { paused || typing || scanning }

    var body: some View {
        Group {
            if finder.found.count > 1 {
                Message(title: "Which monitor?", text: "More than one is running on this Wi-Fi.") { EmptyView() } actions: {
                    ForEach(finder.found) { m in
                        Button(m.name) { reg.use(m.url.absoluteString) }.buttonStyle(QuietButton())
                    }
                }
            } else if finder.found.isEmpty && (waited || finder.problem != nil) {
                Message(title: "Can’t find your monitor", text: "Check Astro Rig Monitor is running on your computer, and that this device is on the same Wi-Fi. If you were asked about finding devices on your network, that needs to be allowed in Settings.") {
                    Image(systemName: "wifi.exclamationmark").font(.system(size: 44)).foregroundStyle(Theme.accent)
                } actions: {
                    Button("Look again") { attempt += 1 }.buttonStyle(MainButton())
                    others
                }
            } else {
                Message(title: "Looking for your monitor", text: "It needs the free Astro Rig Monitor running on your Mac, PC, Raspberry Pi or NAS, on the same Wi-Fi as this device.") {
                    ProgressView().controlSize(.large).tint(Theme.accent)
                } actions: { others }
            }
        }
        .background(Theme.bg)
        .task(id: attempt) {
            waited = false
            finder.stop()
            finder.start()
            try? await Task.sleep(for: .seconds(8))
            if !Task.isCancelled { waited = true }
        }
        .task(id: "\(finder.found.map(\.name))\(busy)") {      // a moment for a second monitor to answer too
            guard finder.found.count == 1, !busy, let only = finder.found.first else { return }
            try? await Task.sleep(for: .seconds(1.5))
            if !Task.isCancelled { reg.use(only.url.absoluteString) }
        }
        .onDisappear { finder.stop() }
        .sheet(isPresented: $typing) { AddressSheet() }
        .sheet(isPresented: $scanning) { QRScanSheet { reg.use($0) } }
    }

    @ViewBuilder private var others: some View {
        Button("Type its address") { typing = true }.buttonStyle(QuietButton())
        Button("Scan the QR code") { scanning = true }.buttonStyle(QuietButton())
        Button("Try the demo") { reg.demo = true }.buttonStyle(QuietButton())
        Link("No monitor yet? It’s free: astroimagingtools.com/arm", destination: URL(string: "https://astroimagingtools.com/arm")!)
            .font(.footnote).foregroundStyle(Theme.muted).frame(minHeight: 44)
    }
}

/// For a monitor the search can't see: another network, or reached over Tailscale.
private struct AddressSheet: View {
    @EnvironmentObject var reg: Registration
    @State private var text = ""
    @State private var problem = ""
    @State private var busy = false
    @FocusState private var focused: Bool
    @Environment(\.dismiss) private var dismiss

    var body: some View {
        ScrollView {  // so Open can be reached with large text and the keyboard up
            VStack(alignment: .leading, spacing: 16) {
                HStack {
                    Text("The monitor’s address").font(.title2.bold()).foregroundStyle(Theme.text)
                    Spacer()
                    Button("Close") { dismiss() }.foregroundStyle(Theme.accent).frame(minHeight: 44)
                }
                TextField("Address", text: $text, prompt: Text(verbatim: "192.168.1.10:8080").foregroundStyle(Theme.muted))
                    .focused($focused).keyboardType(.URL).textInputAutocapitalization(.never).autocorrectionDisabled()
                    .submitLabel(.go).onSubmit(go).padding(16)
                    .background(Theme.panel, in: .rect(cornerRadius: 12)).foregroundStyle(Theme.text)
                Text(problem.isEmpty ? "The address of the monitor’s web page, as in your browser." : problem).font(.callout)
                    .foregroundStyle(problem.isEmpty ? Theme.text2 : Theme.amber)
                Button(busy ? "Looking…" : "Open", action: go).buttonStyle(MainButton())
                    .disabled(busy || text.trimmingCharacters(in: .whitespaces).isEmpty)
            }
            .padding(24).frame(maxWidth: 480).frame(maxWidth: .infinity)
        }
        .scrollBounceBehavior(.basedOnSize).background(Theme.bg).presentationDetents([.medium, .large])
        .tint(Theme.accent).preferredColorScheme(.dark)
        .onAppear { focused = true }
    }

    private func go() {
        guard !busy, !text.trimmingCharacters(in: .whitespaces).isEmpty else { return }
        busy = true
        Task {
            let there = await Self.answering(text)
            busy = false
            if let there { reg.use(there); dismiss() } else {
                problem = "No monitor answered there. Check the address, and that this device can reach it."
            }
        }
    }

    /// The address as typed, or on the monitor's usual port, whichever answers as a monitor.
    private static func answering(_ typed: String) async -> String? {
        let t = typed.trimmingCharacters(in: .whitespaces)
        guard let u = URL(string: t.contains("://") ? t : "http://" + t), let host = u.host, !host.isEmpty else { return nil }
        var tries = [u]
        if u.port == nil, u.scheme == "http", var c = URLComponents(url: u, resolvingAgainstBaseURL: false) {
            c.port = 8080
            if let v = c.url { tries.append(v) }
        }
        for base in tries {
            guard let url = URL(string: "/state.json", relativeTo: base) else { continue }
            var req = URLRequest(url: url)
            req.timeoutInterval = 6
            if let (data, resp) = try? await URLSession.shared.data(for: req), (resp as? HTTPURLResponse)?.statusCode == 200,
               let o = try? JSONSerialization.jsonObject(with: data) as? [String: Any], o["rigs"] != nil {
                return base.absoluteString
            }
        }
        return nil
    }
}

/// A picture, a title, a line about it and what to do next, in the middle of the screen.
struct Message<Icon: View, Actions: View>: View {
    let title: String, text: String
    @ViewBuilder let icon: Icon
    @ViewBuilder let actions: Actions
    var body: some View {
        GeometryReader { geo in
            ScrollView {
                VStack(spacing: 14) {
                    icon.frame(minHeight: 60)
                    Text(title).font(.title.bold()).foregroundStyle(Theme.text)
                    Text(text).foregroundStyle(Theme.text2)
                    VStack(spacing: 10) { actions }.padding(.top, 18)
                }
                .multilineTextAlignment(.center).frame(maxWidth: 420).padding(24)
                .frame(maxWidth: .infinity, minHeight: geo.size.height)     // in the middle; scrolls when the text is large
            }
            .scrollBounceBehavior(.basedOnSize)
        }
    }
}

/// Across the top of every screen in the demo, so it's always clear the rigs are made up.
struct DemoBar: View {
    let leave: () -> Void
    var body: some View {
        HStack {
            Text("Demo: made-up rigs").font(.subheadline.weight(.semibold)).foregroundStyle(Theme.text)
            Spacer()
            Button("Leave demo", action: leave).font(.subheadline.bold()).foregroundStyle(Theme.accent).frame(minHeight: 44)
        }
        .lineLimit(1).dynamicTypeSize(...DynamicTypeSize.xxLarge)      // stays one line, like the bar under it
        .padding(.horizontal, 16).background(Theme.panel)
    }
}

/// The tools' main button: filled with the accent, as wide as its column.
struct MainButton: ButtonStyle {
    @Environment(\.isEnabled) private var on
    func makeBody(configuration c: Configuration) -> some View {
        c.label.font(.headline).foregroundStyle(Theme.onAccent).frame(maxWidth: .infinity, minHeight: 56)
            .background(Theme.accent, in: .rect(cornerRadius: 14)).opacity(!on ? 0.4 : c.isPressed ? 0.7 : 1).contentShape(.rect)
    }
}

/// The tools' other buttons: the same shape on a grey panel.
struct QuietButton: ButtonStyle {
    func makeBody(configuration c: Configuration) -> some View {
        c.label.font(.headline).foregroundStyle(Theme.text).frame(maxWidth: .infinity, minHeight: 52)
            .background(Theme.panel, in: .rect(cornerRadius: 14)).opacity(c.isPressed ? 0.7 : 1).contentShape(.rect)
    }
}

extension ToolbarContent {
    /// Without the grey glass bubble iOS 26 puts behind a bar's buttons, as in the other tools.
    @ToolbarContentBuilder func plain() -> some ToolbarContent {
        if #available(iOS 26.0, *) { sharedBackgroundVisibility(.hidden) } else { self }
    }
}
