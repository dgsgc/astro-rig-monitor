// Each rig's status for the menu bar and the menu, read from the monitor's /state.json.
// Same rules as the web page: a rig with no update for 30 s, or a bridge with no heartbeat,
// counts as "no data", which is a fault only while the rig is armed.

import AppKit

struct RigStatus: Identifiable {
    enum Look { case idle, ok, warn, alert, fault }

    let id: String
    let name: String
    let look: Look
    let figure: String?      // total RMS ("0.54"), or frame count for a tracker ("12/40")
    let text: String         // what the rig is doing

    init(_ d: [String: Any], bridgeTs: Double) {
        id = d["id"] as? String ?? "?"
        let s = d["state"] as? [String: Any] ?? [:]
        name = s["name"] as? String ?? d["name"] as? String ?? id
        let now = Date().timeIntervalSince1970
        let armed = s["armed"] as? Bool ?? false
        let ts = s["ts"] as? Double ?? 0
        let stale = s.isEmpty || now - ts > 30 || now - bridgeTs > 30
        let level = s["level"] as? String ?? "idle"

        if stale { look = armed ? .fault : .idle }
        else { look = level == "ok" ? .ok : level == "warn" ? .warn : level == "alert" ? .alert : .idle }

        if s["kind"] as? String == "tracker", let tr = s["tracker"] as? [String: Any],
           let f = tr["frame"] as? Int, let n = tr["total"] as? Int, n > 0 {
            figure = stale ? nil : "\(f)/\(n)"
        } else if let sc = s["screen"] as? [String: Any], let t = sc["total"] as? Double {
            figure = stale ? nil : String(format: "%.2f", t)
        } else {
            figure = nil
        }

        let state = s["state"] as? String ?? ""
        if s.isEmpty { text = "Waiting for data" }
        else if stale { text = "No data" }
        else if (level == "warn" || level == "alert"), let r = s["reason_text"] as? String { text = r }
        else if s["link"] as? String == "asleep" { text = "Daytime: back at dusk" }
        else if s["link"] as? String == "down" { text = "Rig offline" }
        else if state == "busy", let task = s["task"] as? String { text = task }
        else if !armed, let ended = s["ended"] as? String { text = ended == "plan" ? "Finished" : "Finished at dawn" }
        else { text = RigStatus.labels[state] ?? state.capitalized }
    }

    var menuLine: String {
        var line = "\(name) · \(text)"
        if let f = figure { line += f.contains("/") ? " · frame \(f)" : " · \(f)″" }
        return line
    }

    static let labels = ["guiding": "Guiding", "dithering": "Dithering", "settling": "Settling", "star_lost": "Star lost",
                         "stopped": "Stopped", "paused": "Paused", "looping": "Looping", "calibrating": "Calibrating",
                         "busy": "Busy", "idle": "Idle", "unknown": "No data", "imaging": "Imaging",
                         "focusing": "Refocusing", "done": "Done", "error": "Error"]

    // The shared design colours (design/suite.css): green, amber, red; grey for idle.
    static func colour(_ l: Look) -> NSColor {
        switch l {
        case .ok: return NSColor(srgbRed: 0x4f / 255, green: 0xb0 / 255, blue: 0x6d / 255, alpha: 1)
        case .warn: return NSColor(srgbRed: 0xf0 / 255, green: 0xa5 / 255, blue: 0x30 / 255, alpha: 1)
        case .alert, .fault: return NSColor(srgbRed: 0xe5 / 255, green: 0x53 / 255, blue: 0x4b / 255, alpha: 1)
        case .idle: return NSColor(white: 0.55, alpha: 1)
        }
    }

    /// One dot: filled in the level's colour; a red ring for an armed rig that can't be seen.
    static func dot(_ l: Look, flashOn: Bool, size: CGFloat = 9) -> NSImage {
        let img = NSImage(size: NSSize(width: size, height: size), flipped: false) { r in
            draw(l, in: r.insetBy(dx: 0.75, dy: 0.75), flashOn: flashOn)
            return true
        }
        img.isTemplate = false
        return img
    }

    private static func draw(_ l: Look, in r: NSRect, flashOn: Bool) {
        let p = NSBezierPath(ovalIn: r)
        let c = colour(l).withAlphaComponent(l == .alert && !flashOn ? 0.25 : 1)
        if l == .fault { c.setStroke(); p.lineWidth = 1.5; p.stroke() } else { c.setFill(); p.fill() }
    }

    /// The menu bar: the scope, then a dot per rig, or each rig's figure in its colour.
    /// The scope is drawn in the menu bar's text colour at drawing time, so it follows light
    /// and dark menu bars like a template image would.
    static func menuBar(_ rigs: [RigStatus], figures: Bool, flashOn: Bool) -> NSImage {
        let h: CGFloat = 16, d: CGFloat = 9, gap: CGFloat = 5
        let scope = NSImage(systemSymbolName: "scope", accessibilityDescription: nil)?
            .withSymbolConfiguration(NSImage.SymbolConfiguration(pointSize: 13, weight: .regular))
        let sw = scope.map { ceil($0.size.width) } ?? 0, lead = sw > 0 ? sw + 6 : 0
        let font = NSFont.monospacedDigitSystemFont(ofSize: 12, weight: .semibold)
        var parts: [(RigStatus, NSAttributedString?)] = []
        var w: CGFloat = 0
        for r in rigs {
            var s: NSAttributedString?
            if figures, let f = r.figure {
                let c = colour(r.look).withAlphaComponent(r.look == .alert && !flashOn ? 0.35 : 1)
                s = NSAttributedString(string: f, attributes: [.font: font, .foregroundColor: c])
                w += ceil(s!.size().width)
            } else {
                w += d
            }
            parts.append((r, s))
        }
        w += gap * CGFloat(max(rigs.count - 1, 0)) + lead
        let img = NSImage(size: NSSize(width: max(w, 1), height: h), flipped: false) { _ in
            if let scope {
                let r = NSRect(x: 0, y: (h - scope.size.height) / 2, width: scope.size.width, height: scope.size.height)
                let tinted = NSImage(size: scope.size, flipped: false) { b in
                    scope.draw(in: b); NSColor.labelColor.set(); b.fill(using: .sourceAtop); return true
                }
                tinted.draw(in: r)
            }
            var x: CGFloat = lead
            for (r, s) in parts {
                if let s {
                    let sz = s.size()
                    s.draw(at: NSPoint(x: x, y: (h - sz.height) / 2))
                    x += ceil(sz.width)
                } else {
                    draw(r.look, in: NSRect(x: x + 0.75, y: (h - d) / 2 + 0.75, width: d - 1.5, height: d - 1.5), flashOn: flashOn)
                    x += d
                }
                x += gap
            }
            return true
        }
        img.isTemplate = false
        return img
    }
}
