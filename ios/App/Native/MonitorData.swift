// What the monitor sends: its /events stream (the same messages as over MQTT; docs/mqtt-spec.md),
// kept as one entry per rig for the native screens. Read-only: nothing here talks back to a rig.

import Foundation
import SwiftUI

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

// MARK: - The monitor connection

@MainActor
final class MonitorFeed: ObservableObject {
    enum Link: Equatable { case off, connecting, live, failed(String) }

    @Published private(set) var rigs: [RigEntry] = []
    @Published private(set) var link: Link = .off
    @Published private(set) var heartbeat: Heartbeat?
    @Published private(set) var version: String?
    /// The monitor's clock minus ours, so "ago" and stale checks don't depend on the phone's clock.
    private(set) var offset: Double = 0

    private(set) var base: URL?
    private var task: Task<Void, Never>?
    private var demo: DemoFeed?
    var isDemo: Bool { demo != nil }
    /// Demo rigs without the demo labels, for App Store and web page screenshots only. Never set by the app:
    /// launch with `-ScreenshotMode YES` (or `defaults write … ScreenshotMode -bool YES`).
    static var screenshotMode: Bool { UserDefaults.standard.bool(forKey: "ScreenshotMode") }
    /// The demo hides as an ordinary monitor in screenshot mode.
    var showsDemo: Bool { isDemo && !Self.screenshotMode }

    var now: Double { Date().timeIntervalSince1970 + offset }

    func start(url: URL?, demo useDemo: Bool) {
        stop()
        rigs = []
        heartbeat = nil
        if useDemo {
            base = nil
            link = .live
            let d = DemoFeed { [weak self] data in self?.apply(data) }
            demo = d
            d.start()
            return
        }
        guard let url else { link = .off; return }
        base = url
        task = Task { [weak self] in await self?.run(url) }
    }

    func stop() {
        task?.cancel()
        task = nil
        demo?.stop()
        demo = nil
        link = .off
    }

    func skyURL(_ rig: RigEntry, large: Bool = true) -> URL? {
        if demo != nil, rig.skyAt != nil { return Bundle.main.url(forResource: "demo-sky", withExtension: "jpg") }
        guard let base, let at = rig.skyAt else { return nil }
        let id = rig.id.addingPercentEncoding(withAllowedCharacters: .urlPathAllowed) ?? rig.id
        return URL(string: "sky/\(large ? "large/" : "")\(id).jpg?at=\(Int(at))", relativeTo: base)
    }

    /// Each all-sky camera once: rigs whose sky_info has the same `cam` share one picture (iPad).
    struct SkyCam: Identifiable { var id: String; var name: String; var rig: RigEntry; var rigNames: [String] }
    func skyCams() -> [SkyCam] {
        var groups: [(key: String, rigs: [RigEntry])] = []
        for rig in rigs where rig.skyAt != nil {
            let key = rig.skyInfo?.cam ?? "rig:" + rig.id
            if let i = groups.firstIndex(where: { $0.key == key }) { groups[i].rigs.append(rig) }
            else { groups.append((key, [rig])) }
        }
        return groups.map { g in
            let names = g.rigs.map(\.name)
            let given = g.rigs.compactMap { $0.skyInfo?.name }.first { !$0.isEmpty }   // sky_name, set on any of them
            return SkyCam(id: g.key, name: given ?? names.joined(separator: ", "), rig: g.rigs[0], rigNames: names)
        }
    }

    /// A preview of the rig's last light frame (N.I.N.A. rigs with nina_url).
    func subURL(_ rig: RigEntry) -> URL? {
        if demo != nil, rig.subAt != nil { return Bundle.main.url(forResource: "demo-sub-\(rig.id)", withExtension: "jpg") }
        guard let base, let at = rig.subAt else { return nil }
        let id = rig.id.addingPercentEncoding(withAllowedCharacters: .urlPathAllowed) ?? rig.id
        return URL(string: "sub/\(id).jpg?at=\(Int(at))", relativeTo: base)
    }

    /// Turns a rig's alerts on or off in the monitor (POST /api/rig/<id>/arm|disarm). Only the
    /// monitor's alerting changes; nothing goes to the rig. Returns an error to show, or nil.
    func setArmed(_ rig: RigEntry, _ on: Bool) async -> String? {
        if let demo {
            if on { demo.disarmed.remove(rig.id) } else { demo.disarmed.insert(rig.id) }
            return nil
        }
        let id = rig.id.addingPercentEncoding(withAllowedCharacters: .urlPathAllowed) ?? rig.id
        guard let base, let url = URL(string: "api/rig/\(id)/\(on ? "arm" : "disarm")", relativeTo: base) else {
            return "Not connected to a monitor."
        }
        var req = URLRequest(url: url)
        req.httpMethod = "POST"
        req.timeoutInterval = 10
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.httpBody = Data("{}".utf8)
        do {
            let (_, resp) = try await URLSession.shared.data(for: req)
            switch (resp as? HTTPURLResponse)?.statusCode ?? 0 {
            case 200: return nil
            case 404: return "This monitor is too old to arm from the app: update it to 0.3.17 or later."
            case 403: return "Arming works only from your own network or Tailscale."
            case let c: return "The monitor said no (\(c))."
            }
        } catch {
            return "Couldn't reach the monitor."
        }
    }

    private func run(_ url: URL) async {
        var wait: UInt64 = 1
        while !Task.isCancelled {
            link = .connecting
            do {
                guard let events = URL(string: "events", relativeTo: url) else { throw URLError(.badURL) }
                var req = URLRequest(url: events)
                req.timeoutInterval = 90           // the monitor pings every 25 s or so
                req.setValue("text/event-stream", forHTTPHeaderField: "Accept")
                let (bytes, resp) = try await URLSession.shared.bytes(for: req)
                guard (resp as? HTTPURLResponse)?.statusCode == 200 else {
                    throw URLError(.badServerResponse)
                }
                link = .live
                wait = 1
                for try await line in bytes.lines {
                    if line.hasPrefix("data:") {
                        apply(Data(line.dropFirst(5).utf8))
                    }
                }
                throw URLError(.networkConnectionLost)
            } catch {
                if Task.isCancelled { return }
                link = .failed((error as? URLError)?.code == .cannotConnectToHost
                               ? "Can't reach the monitor" : error.localizedDescription)
                try? await Task.sleep(nanoseconds: wait * 1_000_000_000)
                wait = min(wait * 2, 15)
            }
        }
    }

    private struct Head: Decodable {
        struct RigName: Decodable { var id: String; var name: String }
        var t: String
        var rig: String?
        var at: Double?
        var version: String?
        var rigs: [RigName]?
    }
    private struct Body<T: Decodable>: Decodable { var d: T? }

    func apply(_ data: Data) {
        let dec = JSONDecoder()
        guard let head = try? dec.decode(Head.self, from: data) else { return }
        if head.t == "hello" {
            version = head.version
            let old = Dictionary(uniqueKeysWithValues: rigs.map { ($0.id, $0) })
            rigs = (head.rigs ?? []).map { old[$0.id] ?? RigEntry(id: $0.id, name: $0.name) }
            return
        }
        if head.t == "heartbeat" {
            if let hb = (try? dec.decode(Body<Heartbeat>.self, from: data))?.d {
                heartbeat = hb
                offset = hb.ts - Date().timeIntervalSince1970
            }
            return
        }
        guard let rid = head.rig, let i = rigs.firstIndex(where: { $0.id == rid }) else { return }
        switch head.t {
        case "state":
            if let s = (try? dec.decode(Body<RigState>.self, from: data))?.d {
                rigs[i].state = s
                if let n = s.name { rigs[i].name = n }
            }
        case "trend": rigs[i].trend = (try? dec.decode(Body<Trend>.self, from: data))?.d
        case "history": rigs[i].history = (try? dec.decode(Body<History>.self, from: data))?.d
        case "frame":
            guard let f = (try? dec.decode(Body<Frame>.self, from: data))?.d else { return }
            var h = rigs[i].history ?? History(n0: f.n)
            if h.n0 == nil { h.n0 = f.n }
            h.ra.append(f.ra)
            h.dec.append(f.dec)
            if f.dither == true { h.dither.append(f.n) }
            let extra = h.ra.count - 100
            if extra > 0 {
                h.ra.removeFirst(extra)
                h.dec.removeFirst(extra)
                h.n0 = (h.n0 ?? 0) + extra
                h.dither.removeAll { $0 < h.n0! }
            }
            rigs[i].history = h
        case "sky": rigs[i].skyAt = head.at
        case "sub": rigs[i].subAt = head.at
        case "sky_info": rigs[i].skyInfo = (try? dec.decode(Body<SkyInfo>.self, from: data))?.d
        default: break
        }
    }
}

// MARK: - Colours (the shared design: design/suite.css, and the web page's own)

enum Theme {
    static func hex(_ v: UInt32) -> Color {
        Color(red: Double((v >> 16) & 0xff) / 255, green: Double((v >> 8) & 0xff) / 255, blue: Double(v & 0xff) / 255)
    }
    /// Night view: red on black, as on the web page and in the other tools. ContentView sets it and redraws.
    nonisolated(unsafe) static var night = UserDefaults.standard.bool(forKey: "NightMode")
    private static func pick(_ day: UInt32, _ red: UInt32) -> Color { hex(night ? red : day) }

    static var bg: Color { pick(0x0f1216, 0x000000) }
    static var row: Color { pick(0x171b21, 0x140504) }
    static var rowAlert: Color { pick(0x4a1716, 0x5c140c) }
    /// Quiet buttons and the demo's bar, as in the other tools.
    static var panel: Color { pick(0x1d2229, 0x220806) }
    static var line: Color { pick(0x2a3038, 0x43110c) }
    static var text: Color { pick(0xe6e9ee, 0xee5545) }
    static var text2: Color { pick(0xa9b2bf, 0xc9402f) }
    static var muted: Color { pick(0x8a94a3, 0xb63b2e) }
    static var grey: Color { pick(0x5c6470, 0x6b1e15) }
    static var green: Color { pick(0x4fb06d, 0x8a281c) }
    static var greenLt: Color { pick(0x6fcf87, 0xd2432f) }
    static var amber: Color { pick(0xf0a530, 0xd93a2b) }
    static var amberLt: Color { pick(0xfac775, 0xff6a55) }
    static var red: Color { pick(0xe5534b, 0xff5a45) }
    static var redLt: Color { pick(0xf7c1c1, 0xff9a88) }
    static var ra: Color { pick(0x4b95e3, 0xff8573) }
    static var dec: Color { pick(0xe0693d, 0xa82f20) }
    /// The app's name, switches and main buttons: green, or red at night; and the text on it.
    static var accent: Color { pick(0x4fb06d, 0xd93a2b) }
    static var onAccent: Color { pick(0x08130c, 0x000000) }
    static var pic: Color { pick(0xdddddd, 0xee5545) }          // captions over pictures
    static var dither: Color { night ? hex(0xee5545).opacity(0.15) : .white.opacity(0.08) }

    /// The stripe and badge colour for a look.
    static func stripe(_ look: String) -> Color {
        switch look {
        case "ok": return green
        case "warn": return amber
        case "alert", "fault": return red
        default: return grey
        }
    }
    /// The big figure's colour (lighter, as on the web page).
    static func figure(_ look: String) -> Color {
        switch look {
        case "ok": return greenLt
        case "warn": return amberLt
        case "alert": return redLt
        default: return text2
        }
    }
}

extension View {
    /// Night view for what the colours above don't reach: pictures, and the system's own forms.
    func nightTint() -> some View {
        grayscale(Theme.night ? 1 : 0).colorMultiply(Theme.night ? Theme.hex(0xee3a2a) : .white)
    }
}
