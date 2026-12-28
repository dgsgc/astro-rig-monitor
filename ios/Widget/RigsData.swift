// The Home Screen widgets' news: one read of the monitor's /state.json, kept so there's something to show (with
// its age) when the monitor can't be reached. Read-only.
//
// iOS decides when a widget may fetch again, often 15 to 60 minutes apart. So each fetch also plans how the widget
// looks as its news ages: after `oldAfter` it loses its colour by itself, with no need to reach the monitor.

import Foundation
import WidgetKit

/// A rig as a widget shows it.
struct WidgetRig: Identifiable, Equatable {
    var id, name: String
    var look: String            // idle, ok, warn, alert (a rig that's armed but can't be seen counts as alert)
    var text: String
    var target: String?
    var frames: String?         // "23 of 60 frames"

    var problem: Int { look == "alert" ? 2 : look == "warn" ? 1 : 0 }
    var spoken: String { "\(name): \(look == "alert" ? "ALERT, " : look == "warn" ? "WARN, " : "")\(text)" }
}

struct Snapshot: Decodable {
    struct Rig: Decodable {
        var id, name: String
        var state: RigState?
        var sky_info: SkyInfo?
        var sky_at, sub_at: Double?
        enum K: String, CodingKey { case id, name, state, sky_info, sky_at, sub_at }
        init(from d: Decoder) throws {
            let c = try d.container(keyedBy: K.self)
            id = try c.decode(String.self, forKey: .id)
            name = try c.decode(String.self, forKey: .name)
            state = try? c.decodeIfPresent(RigState.self, forKey: .state)       // one odd rig mustn't blank the rest
            sky_info = try? c.decodeIfPresent(SkyInfo.self, forKey: .sky_info)
            sky_at = try? c.decodeIfPresent(Double.self, forKey: .sky_at)
            sub_at = try? c.decodeIfPresent(Double.self, forKey: .sub_at)
        }
    }
    var ts: Double
    var heartbeat: Heartbeat?
    var rigs: [Rig]

    var shown: [WidgetRig] {
        rigs.map { r in
            let i = RowInfo(r.state, beat: heartbeat?.ts, now: ts)
            var frames: String?
            if let t = r.state?.tracker, let n = t.frame, let of = t.total, of > 0 { frames = "\(n) of \(of) frames" }
            else if let p = r.state?.app?.plan, let n = p.target_done {
                frames = (p.target_total ?? 0) > 0 ? "\(n) of \(p.target_total!) frames" : "\(n) frames"
            }
            return WidgetRig(id: r.id, name: r.state?.name ?? r.name, look: i.look == "fault" ? "alert" : i.look, text: i.text,
                             target: r.state?.planTarget ?? r.state?.tracker?.plan, frames: frames)
        }
    }
}

enum News {
    static let oldAfter: TimeInterval = 30 * 60

    case noMonitor
    case none                                                       // never reached it
    case rigs([WidgetRig], at: Date, reached: Bool)

    static let sample: [WidgetRig] = [
        .init(id: "a", name: "Refractor", look: "ok", text: "Guiding", target: "Heart Nebula", frames: "23 of 60 frames"),
        .init(id: "b", name: "Newtonian", look: "warn", text: "RMS high", target: "M81 and M82", frames: "14 of 80 frames"),
        .init(id: "c", name: "RC8", look: "alert", text: "Star lost", target: "M31", frames: "31 of 40 frames"),
        .init(id: "d", name: "Tracker", look: "ok", text: "Imaging", target: "Rosette Nebula", frames: "48 of 120 frames"),
    ]

    static func fetch() async -> News {
        if AppShare.demo { return .rigs(sample, at: .now, reached: true) }
        guard let base = AppShare.url(AppShare.monitor), let url = URL(string: "state.json", relativeTo: base) else { return .noMonitor }
        var req = URLRequest(url: url, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 10)
        req.setValue("application/json", forHTTPHeaderField: "Accept")
        let store = AppShare.store
        if let (data, resp) = try? await URLSession.shared.data(for: req), (resp as? HTTPURLResponse)?.statusCode == 200,
           let s = try? JSONDecoder().decode(Snapshot.self, from: data) {
            store?.set(data, forKey: "News")
            store?.set(Date.now, forKey: "NewsAt")
            store?.set(AppShare.monitor, forKey: "NewsFrom")
            return .rigs(s.shown, at: .now, reached: true)
        }
        guard store?.string(forKey: "NewsFrom") == AppShare.monitor, let data = store?.data(forKey: "News"),
              let at = store?.object(forKey: "NewsAt") as? Date, let s = try? JSONDecoder().decode(Snapshot.self, from: data) else { return .none }
        return .rigs(s.shown, at: at, reached: false)
    }
}

struct RigsEntry: TimelineEntry {
    var date: Date
    var news: News
}

struct RigsProvider: TimelineProvider {
    func placeholder(in context: Context) -> RigsEntry { RigsEntry(date: .now, news: .rigs(News.sample, at: .now, reached: true)) }

    func getSnapshot(in context: Context, completion: @escaping (RigsEntry) -> Void) {
        if context.isPreview { return completion(placeholder(in: context)) }
        Task { completion(RigsEntry(date: .now, news: await News.fetch())) }
    }

    func getTimeline(in context: Context, completion: @escaping (Timeline<RigsEntry>) -> Void) {
        Task {
            let news = await News.fetch()
            completion(Timeline(entries: Ageing.dates(from: Ageing.start(news)).map { RigsEntry(date: $0, news: news) },
                                policy: .after(.now + 15 * 60)))
        }
    }
}

/// When a widget changes by itself as its news gets older.
enum Ageing {
    static func start(_ n: News) -> Date { if case .rigs(_, let at, _) = n { at } else { .now } }

    /// Now, every 5 minutes until it's old, then less and less often for two days.
    static func dates(from at: Date, now: Date = .now) -> [Date] {
        let steps: [Double] = Array(stride(from: 5, to: 30, by: 5)) + [30, 45, 60, 75, 90, 105, 120] + Array(stride(from: 150, through: 720, by: 30)) + Array(stride(from: 780, through: 2880, by: 60))
        return [now] + steps.map { at + $0 * 60 }.filter { $0 > now }
    }

    static func ago(_ at: Date, _ now: Date) -> String {
        let m = max(0, Int((now.timeIntervalSince(at) + 1) / 60))
        return m < 1 ? "Just now" : "\(m) min ago"
    }
    static func old(_ at: Date, _ now: Date) -> String {
        let m = max(0, Int((now.timeIntervalSince(at) + 1) / 60))
        if m < 60 { return "\(m) min" }
        if m >= 48 * 60 { return "\(m / 1440) days" }
        return m < 24 * 60 && m % 60 != 0 ? "\(m / 60) h \(m % 60) min" : "\(m / 60) h"
    }
}
