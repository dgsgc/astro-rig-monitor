// What the Live Activity shows. The monitor (arm/live.py) sends ContentState as JSON in each
// push, so the field names here must match it, and the type name must match ATTRIBUTES_TYPE there.

import ActivityKit
import SwiftUI

struct RigActivityAttributes: ActivityAttributes {
    struct Rig: Codable, Hashable, Identifiable {
        var id: String
        var name: String
        var look: String        // idle, ok, warn, alert, or fault (an armed rig that can't be seen)
        var figure: String?     // total RMS ("0.63"), or frames for a tracker ("12/40")
        var text: String        // what the rig is doing
        var trend: [Double?]?   // total RMS over the last 10 minutes (guiding rigs; nil = a gap)
        var lim: Double?        // the rig's alert level, the top of the small graph's scale
    }

    struct ContentState: Codable, Hashable {
        var rigs: [Rig]
        var worst: String
        var ts: Double          // when the monitor sent it (Unix time)
    }

    var title: String
}

extension RigActivityAttributes.Rig {
    var color: Color { Look.color(look) }
    /// Words go on a small line under the rig, only when it needs a look.
    var showsText: Bool { look != "ok" }
    /// The figure with its unit: arcseconds for guiding, nothing for a tracker's frame count.
    var figureText: String? {
        guard let f = figure else { return nil }
        return f.contains("/") ? f : f + "″"
    }
}

enum Look {
    // The shared design colours (design/suite.css): green, amber, red; grey for idle.
    static func color(_ look: String) -> Color {
        switch look {
        case "ok": return Color(red: 0x4f / 255, green: 0xb0 / 255, blue: 0x6d / 255)
        case "warn": return Color(red: 0xf0 / 255, green: 0xa5 / 255, blue: 0x30 / 255)
        case "alert", "fault": return Color(red: 0xe5 / 255, green: 0x53 / 255, blue: 0x4b / 255)
        default: return Color(white: 0.55)
        }
    }
}

/// A rig's dot: filled in its colour; a ring for an armed rig that can't be seen.
struct LookDot: View {
    var look: String
    var size: CGFloat = 10
    var body: some View {
        if look == "fault" {
            Circle().strokeBorder(Look.color(look), lineWidth: 2).frame(width: size, height: size)
        } else {
            Circle().fill(Look.color(look)).frame(width: size, height: size)
        }
    }
}

/// The app's mark, as on the website and the app icon: a green ring with four ticks (32-unit grid).
struct AppMark: View {
    var size: CGFloat = 18
    var body: some View {
        Canvas { ctx, sz in
            let k = sz.width / 32
            var p = Path()
            p.addEllipse(in: CGRect(x: 5 * k, y: 5 * k, width: 22 * k, height: 22 * k))
            for (a, b) in [((16, 2), (16, 10)), ((16, 22), (16, 30)), ((2, 16), (10, 16)), ((22, 16), (30, 16))] {
                p.move(to: CGPoint(x: CGFloat(a.0) * k, y: CGFloat(a.1) * k))
                p.addLine(to: CGPoint(x: CGFloat(b.0) * k, y: CGFloat(b.1) * k))
            }
            ctx.stroke(p, with: .color(Look.color("ok")), lineWidth: 3 * k)
        }
        .frame(width: size, height: size)
        .accessibilityLabel("Astro Rig Monitor")
    }
}

/// The mark in a round badge on the app icon's dark background, like a small app icon.
struct AppBadge: View {
    var size: CGFloat = 28
    var body: some View {
        ZStack {
            Circle().fill(Color(red: 0x17 / 255, green: 0x1b / 255, blue: 0x21 / 255))
            Circle().strokeBorder(Color.white.opacity(0.12), lineWidth: 1)
            AppMark(size: size * 0.66)
        }
        .frame(width: size, height: size)
    }
}

extension RigActivityAttributes.ContentState {
    /// Made-up rigs, for demo mode's sample Live Activity.
    static var sample: Self { Self(rigs: [
        .init(id: "a", name: "Refractor", look: "ok", figure: "0.62", text: "Guiding",
              trend: wave(0.6, 0.06), lim: 1.5),
        .init(id: "b", name: "Newtonian", look: "warn", figure: "1.21", text: "RMS high for 30 s",
              trend: rising, lim: 1.5),
        .init(id: "c", name: "RC8", look: "alert", figure: "1.84", text: "Star lost",
              trend: lost, lim: 1.5),
        .init(id: "d", name: "Tracker", look: "ok", figure: "12/40", text: "Imaging"),
    ], worst: "alert", ts: sampleTime) }

    private static func wave(_ mid: Double, _ amp: Double) -> [Double?] {
        (0..<30).map { (i: Int) -> Double? in
            let x = Double(i)
            return mid + amp * sin(x * 0.9) + amp * 0.5 * cos(x * 2.3)
        }
    }
    private static var rising: [Double?] {
        (0..<30).map { (i: Int) -> Double? in 0.7 + Double(i) * 0.018 + (i % 3 == 0 ? 0.05 : 0) }
    }
    private static var lost: [Double?] {
        let head: [Double?] = Array(wave(0.55, 0.05).prefix(24))
        let tail: [Double?] = [0.9, 1.3, 1.84, nil, nil, nil]
        return head + tail
    }

    /// Now, or for screenshots a fixed time (`-ScreenshotTime <seconds since 1970>`) to match the status bar.
    private static var sampleTime: TimeInterval {
        let t = UserDefaults.standard.double(forKey: "ScreenshotTime")
        return t > 0 ? t : Date().timeIntervalSince1970
    }
}
