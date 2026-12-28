// One rig as the monitor describes it, and how it looks (OK, WARN, ALERT, idle). Shared by the iPhone and iPad
// screens, the Apple TV app and the Home Screen widgets, so they can't disagree.

import Foundation

// MARK: - Messages (only the fields the screens use; anything else is ignored)

struct RigState: Decodable, Equatable {
    struct Screen: Decodable, Equatable { var total, ra, dec, peak: Double?; var frames: Int? }
    struct Thresholds: Decodable, Equatable { var warn, alert: Double? }
    struct Plan: Decodable, Equatable {
        var target: String?
        var target_done, target_total, done, total, target_index, targets: Int?
        var finished: Bool?
    }
    struct LastAF: Decodable, Equatable { var ts: Double?; var ok: Bool?; var hfr: Double? }
    struct LastFrame: Decodable, Equatable { var ts: Double?; var hfr: Double?; var stars: Int? }
    /// Plan details: an ASIAIR's app port, or N.I.N.A.'s Advanced API (`source` "nina", no planned totals).
    struct AppInfo: Decodable, Equatable {
        var source: String?
        var activity: String?; var plan: Plan?; var filter: String?; var exposure_s: Double?; var last_af: LastAF?
        var last_frame: LastFrame?
    }
    struct Dew: Decodable, Equatable { var online: Bool?; var spread: Double?; var duty: Double?; var warn: Bool? }
    struct Tracker: Decodable, Equatable {
        var state_text: String?
        var frame, total: Int?
        var remaining_s, star_size: Double?
        var stars: Int?
        var plan, panel_name: String?
        var panel, panels: Int?
        var error: String?
    }

    var ts: Double?
    var name: String?
    var kind: String?
    var link, state, task, level, reason, reason_text: String?
    var since: Double?
    var armed: Bool?
    var screen: Screen?
    var alert_total, last_good_total: Double?
    var thresholds: Thresholds?
    var snr: Double?
    var snr_trend: String?
    var star_mass, hfd: Double?
    var last_frame_ts, guiding_since: Double?
    var dithers, settle_fails: Int?
    var ended: String?
    var app: AppInfo?
    var dew: Dew?
    var tracker: Tracker?

    var isTracker: Bool { kind == "tracker" }

    /// What's being imaged, for the main screen: the target, then "Ha · 23/40" (ASIAIR plan) or
    /// "OIII · 43 tonight" (N.I.N.A., which has no planned total). Nil without plan details.
    var planTarget: String? { app?.plan?.target }
    /// How far through the target's planned frames (ASIAIR plans, and N.I.N.A. with Target Scheduler).
    var planFraction: Double? {
        guard let p = app?.plan, let total = p.target_total, total > 0 else { return nil }
        return min(1, max(0, Double(p.target_done ?? 0) / Double(total)))
    }
    var planProgress: String? {
        guard let a = app, let p = a.plan, p.target != nil else { return nil }
        var parts: [String] = []
        if let f = a.filter { parts.append(f) }
        if let total = p.target_total, total > 0 {
            parts.append("\(p.target_done ?? 0)/\(total)")
        } else if let n = p.target_done {
            parts.append("\(n) tonight")
        }
        return parts.isEmpty ? nil : parts.joined(separator: " · ")
    }
}

struct Trend: Decodable, Equatable { var step: Double?; var total: [Double?] }

struct History: Decodable, Equatable {
    var n0: Int?
    var ra: [Double?] = []
    var dec: [Double?] = []
    var dither: [Int] = []
    var kind: String?
    var size: [Double?]?
}

struct Frame: Decodable { var n: Int; var ra: Double?; var dec: Double?; var dither: Bool?; var settling: Bool? }

struct SkyInfo: Decodable, Equatable {
    var ok: Bool?; var image_ts: Double?; var ts: Double?
    var cam: String?        // the same for rigs that share an all-sky camera
    var name: String?       // the monitor's sky_name for it, if set
}

struct Heartbeat: Decodable, Equatable { var ts: Double; var version: String? }

// MARK: - One rig, as the screens see it

struct RigEntry: Identifiable, Equatable {
    let id: String
    var name: String
    var state: RigState?
    var trend: Trend?
    var history: History?
    var skyAt: Double?
    var skyInfo: SkyInfo?
    var subAt: Double?      // the last light frame's preview (N.I.N.A. rigs), when it was taken
}

/// How a rig looks right now: the same rules as the web page, the Mac menu bar and the Live Activity
/// (arm/live.py rig_row).
struct RowInfo {
    var look: String        // idle, ok, warn, alert, fault
    var figure: String?     // "0.62" or "12/40"
    var text: String

    static let staleAfter: Double = 30

    init(_ s: RigState?, beat: Double?, now: Double) {
        let armed = s?.armed ?? false
        let stale = s == nil || now - (s?.ts ?? 0) > Self.staleAfter || now - (beat ?? 0) > Self.staleAfter
        let level = s?.level ?? "idle"
        look = stale ? (armed ? "fault" : "idle") : (["ok", "warn", "alert"].contains(level) ? level : "idle")
        if !stale, let s, s.isTracker, let f = s.tracker?.frame, let t = s.tracker?.total, t > 0 {
            figure = "\(f)/\(t)"
        } else if !stale, let t = s?.screen?.total {
            figure = String(format: "%.2f", t)
        }
        let state = s?.state ?? ""
        if s == nil { text = "Waiting for data" }
        else if stale { text = "No data" }
        else if ["warn", "alert"].contains(level), let r = s?.reason_text, !r.isEmpty { text = r }
        else if s?.link == "asleep" { text = "Daytime: back at dusk" }
        else if s?.link == "down" { text = "Rig offline" }
        else if state == "busy", let t = s?.task { text = t }
        else if !armed, let e = s?.ended { text = e == "plan" ? "Finished" : "Finished at dawn" }
        else { text = Self.labels[state] ?? state.capitalized }
    }

    static let labels = ["guiding": "Guiding", "dithering": "Dithering", "settling": "Settling",
                         "star_lost": "Star lost", "stopped": "Stopped", "paused": "Paused", "looping": "Looping",
                         "calibrating": "Calibrating", "busy": "Busy", "idle": "Idle", "unknown": "No data",
                         "imaging": "Imaging", "focusing": "Refocusing", "done": "Done", "error": "Error"]
}

/// "30 s", "5 m", "2 h 5 m": the web page's way of saying how long.
func elapsed(_ s: Double) -> String {
    let s = max(0, Int(s))
    if s < 60 { return "\(s) s" }
    if s < 3600 { return "\(s / 60) m" }
    if s >= 48 * 3600 { return "\(s / 86400) d" }
    let m = (s % 3600) / 60
    return m == 0 ? "\(s / 3600) h" : "\(s / 3600) h \(m) m"
}
