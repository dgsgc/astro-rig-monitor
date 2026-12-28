// What the app hands to its Home Screen widgets, through the app group they share: which monitor to ask, and
// whether the demo is on. Nothing else; the widgets fetch their own figures and keep the last ones here.

import Foundation

enum AppShare {
    static let store: UserDefaults? = (Bundle.main.object(forInfoDictionaryKey: "ARMAppGroup") as? String)
        .flatMap { UserDefaults(suiteName: $0) }

    static var monitor: String { store?.string(forKey: "Monitor") ?? "" }
    static var demo: Bool { store?.bool(forKey: "Demo") ?? false }

    /// Returns whether anything changed, so the widgets are only reloaded when it matters.
    @discardableResult static func set(monitor m: String, demo d: Bool) -> Bool {
        guard let store, m != monitor || d != demo else { return false }
        store.set(m, forKey: "Monitor")
        store.set(d, forKey: "Demo")
        return true
    }

    /// The monitor's web address from what was typed, found or scanned ("192.168.1.10:8080" is enough).
    static func url(_ s: String) -> URL? {
        let s = s.trimmingCharacters(in: .whitespaces)
        guard !s.isEmpty else { return nil }
        return URL(string: s.contains("://") ? s : "http://" + s)
    }
}
