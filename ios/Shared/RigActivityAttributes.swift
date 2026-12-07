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

#if DEBUG
extension RigActivityAttributes.ContentState {
    static let preview = Self(rigs: [
        .init(id: "a", name: "Refractor", look: "ok", figure: "0.62", text: "Guiding"),
        .init(id: "b", name: "Newtonian", look: "warn", figure: "1.21", text: "RMS high for 30 s"),
        .init(id: "c", name: "RC8", look: "alert", figure: "1.84", text: "Star lost"),
        .init(id: "d", name: "Tracker", look: "ok", figure: "12/40", text: "Imaging"),
    ], worst: "alert", ts: Date().timeIntervalSince1970)
}
#endif
