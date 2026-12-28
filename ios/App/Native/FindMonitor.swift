// Finding the monitor without typing its address: monitors announce themselves on the home network
// (Bonjour, `_arm._tcp`; arm/bonjour.py), and the Mac menu's "Open on Your Phone…" QR code holds the address.

import Network
import SwiftUI
#if os(iOS)
import VisionKit
#endif

struct FoundMonitor: Identifiable, Equatable {
    var id: String { name }
    var name: String
    var url: URL
}

/// Lists the monitors announcing themselves on this network, with an address each.
@MainActor
final class MonitorFinder: ObservableObject {
    @Published private(set) var found: [FoundMonitor] = []
    @Published private(set) var searching = false
    @Published private(set) var problem: String?

    private var browser: NWBrowser?
    private var resolving: [String: NWConnection] = [:]
    private var latest: Set<NWBrowser.Result> = []
    /// How long one address lookup may take, and the wait before trying again (e.g. while the monitor restarts).
    private let resolveLimit: TimeInterval = 8
    private let retryAfter: TimeInterval = 3

    func start() {
        guard browser == nil else { return }
        #if DEBUG && targetEnvironment(simulator)
        // A test build must not find, and register with, a real monitor on this network. ARM_FIND in the launch
        // environment says what the search gives: none (the default), one or two made-up ones, or real.
        let find = ProcessInfo.processInfo.environment["ARM_FIND"] ?? "none"
        if find != "real" {
            found = ["one": 1, "two": 2][find].map { n in
                (1...n).map { FoundMonitor(name: "Test monitor \($0)", url: URL(string: "http://127.0.0.1:809\($0)/")!) }
            } ?? []
            return
        }
        #endif
        let b = NWBrowser(for: .bonjour(type: "_arm._tcp", domain: nil), using: .tcp)
        b.stateUpdateHandler = { [weak self] state in
            Task { @MainActor in
                switch state {
                case .ready: self?.searching = true; self?.problem = nil
                case .failed(let e), .waiting(let e):
                    self?.searching = false
                    self?.problem = "Can't search this network (\(e.localizedDescription)). Local Network must be on for Rig Monitor in Settings → Privacy & Security."
                default: break
                }
            }
        }
        b.browseResultsChangedHandler = { [weak self] results, _ in
            Task { @MainActor in self?.update(results) }
        }
        b.start(queue: .main)
        browser = b
    }

    func stop() {
        browser?.cancel()
        browser = nil
        resolving.values.forEach { $0.cancel() }
        resolving = [:]
        latest = []
        searching = false
    }

    /// The name the monitor at this address announces, if it's one found on this Wi-Fi.
    func name(of address: String) -> String? {
        let t = { (s: String) in s.lowercased().trimmingCharacters(in: CharacterSet(charactersIn: "/ ")) }
        return found.first { t($0.url.absoluteString) == t(address) }?.name
    }

    private func update(_ results: Set<NWBrowser.Result>) {
        latest = results
        let names = Set(results.compactMap { r -> String? in
            if case .service(let name, _, _, _) = r.endpoint { return name }
            return nil
        })
        found.removeAll { !names.contains($0.name) }
        for r in results {
            guard case .service(let name, _, _, _) = r.endpoint,
                  !found.contains(where: { $0.name == name }), resolving[name] == nil else { continue }
            resolve(name, r.endpoint)
        }
    }

    /// The service name only says "a monitor is here"; connecting once gives its IPv4 address and port.
    private func resolve(_ name: String, _ endpoint: NWEndpoint) {
        let params = NWParameters.tcp
        if let ip = params.defaultProtocolStack.internetProtocol as? NWProtocolIP.Options {
            ip.version = .v4
        }
        let c = NWConnection(to: endpoint, using: params)
        resolving[name] = c
        c.stateUpdateHandler = { [weak self] state in
            Task { @MainActor in
                guard let self else { return }
                switch state {
                case .ready:
                    if case .hostPort(let host, let port) = c.currentPath?.remoteEndpoint {
                        var h = "\(host)"
                        if let i = h.firstIndex(of: "%") { h = String(h[..<i]) }
                        if h.contains(":") { h = "[\(h)]" }
                        if let url = URL(string: "http://\(h):\(port.rawValue)/") {
                            self.found.removeAll { $0.name == name }
                            self.found.append(FoundMonitor(name: name, url: url))
                            self.found.sort { $0.name < $1.name }
                        }
                    }
                    c.cancel()
                    self.resolving[name] = nil
                case .waiting, .failed:
                    // e.g. announced but not answering yet: give up on this try and look again shortly
                    c.cancel()
                case .cancelled:
                    if self.resolving[name] === c {
                        self.resolving[name] = nil
                        self.retrySoon()
                    }
                default: break
                }
            }
        }
        c.start(queue: .main)
        DispatchQueue.main.asyncAfter(deadline: .now() + resolveLimit) { [weak self, weak c] in
            guard let self, let c, self.resolving[name] === c else { return }
            c.cancel()                      // taking too long: .cancelled above retries
        }
    }

    private func retrySoon() {
        DispatchQueue.main.asyncAfter(deadline: .now() + retryAfter) { [weak self] in
            guard let self, self.browser != nil else { return }
            self.update(self.latest)
        }
    }
}

/// The monitor's address from a QR code: anything with http(s), a host and maybe a port.
func monitorAddress(fromQR text: String) -> String? {
    guard let u = URL(string: text.trimmingCharacters(in: .whitespacesAndNewlines)),
          let scheme = u.scheme?.lowercased(), scheme == "http" || scheme == "https",
          let host = u.host, !host.isEmpty else { return nil }
    return "\(scheme)://\(host.contains(":") ? "[\(host)]" : host)\(u.port.map { ":\($0)" } ?? "")/"
}

#if os(iOS)
/// The camera, looking for the QR code the Mac menu shows (Open on Your Phone…).
struct QRScanSheet: View {
    var done: (String) -> Void
    @Environment(\.dismiss) private var dismiss
    @State private var wrong: String?

    var body: some View {
        NavigationStack {
            Group {
                if DataScannerViewController.isSupported && DataScannerViewController.isAvailable {
                    ZStack(alignment: .bottom) {
                        QRScanner { text in
                            if let a = monitorAddress(fromQR: text) {
                                done(a)
                                dismiss()
                            } else {
                                wrong = "That code isn't a monitor's address."
                            }
                        }
                        .ignoresSafeArea()
                        Text(wrong ?? "Point at the code in your monitor's menu: Open on Your Phone…")
                            .font(.subheadline).padding(12)
                            .background(.ultraThinMaterial, in: RoundedRectangle(cornerRadius: 10))
                            .padding(.bottom, 30)
                    }
                } else {
                    ContentUnavailableView("No camera", systemImage: "camera",
                                           description: Text("This device can't scan codes. Type the address instead."))
                }
            }
            .navigationTitle("Scan the QR code")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .topBarLeading) { Button("Cancel") { dismiss() } }.plain() }
        }
    }
}

struct QRScanner: UIViewControllerRepresentable {
    var found: (String) -> Void

    func makeUIViewController(context: Context) -> DataScannerViewController {
        let vc = DataScannerViewController(recognizedDataTypes: [.barcode(symbologies: [.qr])],
                                           qualityLevel: .fast, isHighlightingEnabled: true)
        vc.delegate = context.coordinator
        return vc
    }

    func updateUIViewController(_ vc: DataScannerViewController, context: Context) {
        if !vc.isScanning { try? vc.startScanning() }
    }

    func makeCoordinator() -> Coordinator { Coordinator(found: found) }

    final class Coordinator: NSObject, DataScannerViewControllerDelegate {
        let found: (String) -> Void
        init(found: @escaping (String) -> Void) { self.found = found }

        func dataScanner(_ scanner: DataScannerViewController, didAdd items: [RecognizedItem],
                         allItems: [RecognizedItem]) {
            for item in items {
                if case .barcode(let b) = item, let text = b.payloadStringValue {
                    found(text)
                    return
                }
            }
        }
    }
}
#endif
