// The Home Screen widgets' news: the monitor's /state.json and the pictures they show, kept in the app group so
// there's something to show (with its age) when the monitor can't be reached. Read-only.
//
// The widgets fetch it themselves when iOS lets them, often 15 to 60 minutes apart. The app saves it as well,
// each time it opens or closes, so what was just on screen is on the Home Screen too.

import Foundation
import ImageIO
import UniformTypeIdentifiers

/// A rig as a widget shows it.
struct WidgetRig: Identifiable, Equatable {
    var id, name: String
    var look: String            // idle, ok, warn, alert (a rig that's armed but can't be seen counts as alert)
    var text: String
    var target: String?
    var frames: String?         // "23 of 60 frames"
    var tracker = false         // never has a last sub

    var problem: Int { look == "alert" ? 2 : look == "warn" ? 1 : 0 }
    var spokenState: String { (look == "alert" ? "ALERT, " : look == "warn" ? "WARN, " : "") + text }
}

/// A picture the monitor has: a rig's last sub, or what an all-sky camera sees.
struct WidgetPicture: Equatable, Identifiable {
    var id: String              // "sub-<rig>" or "sky-<camera>"
    var name: String            // the rig, or the camera
    var path: String            // where the monitor serves it
    var at: Date                // when it was taken
    var answering = true        // the camera's last answer was good
    var rigs: [String] = []     // the rigs that share this camera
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
        var shownName: String { state?.name ?? name }
        var path: String { id.addingPercentEncoding(withAllowedCharacters: .urlPathAllowed) ?? id }
    }
    var ts: Double
    var heartbeat: Heartbeat?
    var rigs: [Rig]
}

/// What was read, and when.
struct News {
    var rigs: [WidgetRig] = []
    var subs: [WidgetPicture] = []      // newest first
    var skies: [WidgetPicture] = []
    var onlyTrackers = false            // rigs that never have a last sub
    var at: Date
    var reached: Bool                   // the latest try got through

    static let oldAfter: TimeInterval = 30 * 60

    init(_ s: Snapshot, at: Date, reached: Bool) {
        self.at = at; self.reached = reached
        // Times come from the monitor's clock: move them to this device's.
        let here = { (t: Double) in Date(timeIntervalSince1970: t + at.timeIntervalSince1970 - s.ts) }
        rigs = s.rigs.map { r in
            let i = RowInfo(r.state, beat: s.heartbeat?.ts, now: s.ts)
            var frames: String?
            if let t = r.state?.tracker, let n = t.frame, let of = t.total, of > 0 { frames = "\(n) of \(of) frames" }
            else if let p = r.state?.app?.plan, let n = p.target_done {
                if let of = p.target_total, of > 0 { frames = "\(n) of \(of) frames" } else { frames = n == 1 ? "1 frame" : "\(n) frames" }
            }
            return WidgetRig(id: r.id, name: r.shownName, look: i.look == "fault" ? "alert" : i.look, text: i.text,
                             target: r.state?.planTarget ?? r.state?.tracker?.plan, frames: frames,
                             tracker: r.state?.isTracker == true)
        }
        onlyTrackers = !s.rigs.isEmpty && s.rigs.allSatisfy { $0.state?.isTracker == true }
        subs = s.rigs.compactMap { r in
            r.sub_at.map { WidgetPicture(id: "sub-" + r.id, name: r.shownName, path: "sub/\(r.path).jpg?at=\(Int($0))", at: here($0)) }
        }.sorted { $0.at > $1.at }
        // Each camera once: rigs whose sky_info has the same `cam` share it.
        for r in s.rigs {
            guard let got = r.sky_at else { continue }
            let id = "sky-" + (r.sky_info?.cam ?? "rig-" + r.id)
            if let i = skies.firstIndex(where: { $0.id == id }) {
                skies[i].rigs.append(r.id)
                continue
            }
            let mates = s.rigs.filter { $0.id == r.id || (r.sky_info?.cam != nil && $0.sky_info?.cam == r.sky_info?.cam) }
            let given = mates.compactMap { $0.sky_info?.name }.first { !$0.isEmpty }
            skies.append(WidgetPicture(id: id, name: given ?? mates.map(\.shownName).joined(separator: ", "),
                                       path: "sky/large/\(r.path).jpg?at=\(Int(got))", at: here(r.sky_info?.image_ts ?? got),
                                       answering: r.sky_info?.ok != false, rigs: [r.id]))
        }
    }

    /// The sub to show: the chosen rig's, or the newest from any rig.
    func sub(for rig: String?) -> WidgetPicture? { rig == nil ? subs.first : subs.first { $0.id == "sub-" + rig! } }
    /// The camera to show: the chosen one, or the one where that sub was taken, or the first.
    func sky(for cam: String?, with sub: WidgetPicture?) -> WidgetPicture? {
        if let cam { return skies.first { $0.id == cam } }
        return skies.first { c in sub.map { s in c.rigs.contains { "sub-" + $0 == s.id } } ?? false } ?? skies.first
    }

    // MARK: reading and keeping it

    enum Answer { case noMonitor, nothing, news(News) }

    /// Reads the monitor, or gives what was kept if it doesn't answer.
    static func fetch() async -> Answer {
        if AppShare.demo { return .news(.sample()) }
        guard let base = AppShare.url(AppShare.monitor), let url = URL(string: "state.json", relativeTo: base) else { return .noMonitor }
        if let k = kept(reached: true), abs(k.at.timeIntervalSinceNow) < 45 { return .news(k) }      // the app has just read it
        let from = AppShare.monitor
        if let data = await get(url), let s = try? JSONDecoder().decode(Snapshot.self, from: data) {
            let now = Date.now
            AppShare.store?.set(["data": data, "at": now, "from": from], forKey: "News")
            return .news(News(s, at: now, reached: true))
        }
        return kept(reached: false).map { .news($0) } ?? .nothing
    }

    static func kept(reached: Bool = false) -> News? {
        guard let d = AppShare.store?.dictionary(forKey: "News"), d["from"] as? String == AppShare.monitor,
              let data = d["data"] as? Data, let at = d["at"] as? Date,
              let s = try? JSONDecoder().decode(Snapshot.self, from: data) else { return nil }
        return News(s, at: at, reached: reached)
    }

    private static func get(_ url: URL) async -> Data? {
        let req = URLRequest(url: url, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 10)
        guard let (data, resp) = try? await URLSession.shared.data(for: req),
              (resp as? HTTPURLResponse)?.statusCode == 200 else { return nil }
        return data
    }
}

/// The pictures' files in the app group: the newest of each, made small enough for a widget.
enum PictureStore {
    static let longSide = 900
    private static var folder: URL? {
        guard let g = AppShare.group, let c = FileManager.default.containerURL(forSecurityApplicationGroupIdentifier: g) else { return nil }
        let f = c.appendingPathComponent("Pictures", isDirectory: true)
        try? FileManager.default.createDirectory(at: f, withIntermediateDirectories: true)
        return f
    }
    private static func file(_ p: WidgetPicture) -> URL? {
        let safe = p.id.map { $0.isLetter || $0.isNumber || $0 == "-" ? String($0) : "_" }.joined()
        return folder?.appendingPathComponent(safe + ".jpg")
    }
    private static func key(_ p: WidgetPicture) -> String { AppShare.monitor + "|" + p.path }
    private static var index: [String: [String: Any]] {
        get { AppShare.store?.dictionary(forKey: "Pictures") as? [String: [String: Any]] ?? [:] }
        set { AppShare.store?.set(newValue, forKey: "Pictures") }
    }

    /// The picture as kept, fetched first if the monitor has a newer one. The answer says when the kept one was
    /// taken: if a newer one couldn't be fetched, that's an older time than asked for.
    static func get(_ p: WidgetPicture, fetch: Bool) async -> (data: Data?, picture: WidgetPicture) {
        guard let f = file(p) else { return (nil, p) }
        if index[p.id]?["key"] as? String == key(p), let d = try? Data(contentsOf: f) { return (d, p) }
        if fetch, let base = AppShare.url(AppShare.monitor),
           // a newer monitor sends a copy this wide; others ignore `w` and send it whole
           let url = URL(string: p.path + "&w=\(longSide)", relativeTo: base) {
            let req = URLRequest(url: url, timeoutInterval: 15)
            if let (tmp, resp) = try? await URLSession.shared.download(for: req) {
                defer { try? FileManager.default.removeItem(at: tmp) }
                if (resp as? HTTPURLResponse)?.statusCode == 200, let small = shrink(tmp, to: longSide) {
                    try? small.write(to: f, options: .atomic)
                    index[p.id] = ["key": key(p), "at": p.at, "monitor": AppShare.monitor]
                    return (small, p)
                }
            }
        }
        if let was = index[p.id], was["monitor"] as? String == AppShare.monitor, let at = was["at"] as? Date, let d = try? Data(contentsOf: f) {
            var older = p
            older.at = at
            return (d, older)
        }
        return (nil, p)
    }

    /// Reads only as much as it needs: a widget has little memory.
    static func shrink(_ url: URL, to side: Int) -> Data? {
        guard let src = CGImageSourceCreateWithURL(url as CFURL, [kCGImageSourceShouldCache: false] as CFDictionary),
              let img = thumbnail(src, side) else { return nil }
        let out = NSMutableData()
        guard let dst = CGImageDestinationCreateWithData(out, UTType.jpeg.identifier as CFString, 1, nil) else { return nil }
        CGImageDestinationAddImage(dst, img, [kCGImageDestinationLossyCompressionQuality: 0.8] as CFDictionary)
        return CGImageDestinationFinalize(dst) ? out as Data : nil
    }

    static func image(_ data: Data, side: Int) -> CGImage? {
        CGImageSourceCreateWithData(data as CFData, [kCGImageSourceShouldCache: false] as CFDictionary).flatMap { thumbnail($0, side) }
    }

    static func grey(_ i: CGImage) -> CGImage? {
        guard let c = CGContext(data: nil, width: i.width, height: i.height, bitsPerComponent: 8, bytesPerRow: 0,
                                space: CGColorSpaceCreateDeviceGray(), bitmapInfo: CGImageAlphaInfo.none.rawValue) else { return nil }
        c.draw(i, in: CGRect(x: 0, y: 0, width: i.width, height: i.height))
        return c.makeImage()
    }

    private static func thumbnail(_ src: CGImageSource, _ side: Int) -> CGImage? {
        CGImageSourceCreateThumbnailAtIndex(src, 0, [kCGImageSourceCreateThumbnailFromImageAlways: true, kCGImageSourceCreateThumbnailWithTransform: true,
                                                     kCGImageSourceThumbnailMaxPixelSize: side, kCGImageSourceShouldCacheImmediately: true] as CFDictionary)
    }
}

extension News {
    /// Made-up rigs, for the widget gallery and the demo.
    static func sample() -> News {
        let now = Date.now
        var n = News(Snapshot(ts: now.timeIntervalSince1970, heartbeat: nil, rigs: []), at: now, reached: true)
        n.rigs = [
            .init(id: "refractor", name: "Refractor", look: "ok", text: "Guiding", target: "Heart Nebula", frames: "23 of 60 frames"),
            .init(id: "newtonian", name: "Newtonian", look: "warn", text: "RMS high", target: "M81 and M82", frames: "14 of 80 frames"),
            .init(id: "rc8", name: "RC8", look: "alert", text: "Star lost", target: "Crescent Nebula", frames: "31 of 40 frames"),
            .init(id: "tracker", name: "Tracker", look: "ok", text: "Imaging", target: "Rosette Nebula", frames: "48 of 120 frames"),
        ]
        n.subs = [WidgetPicture(id: "sub-rc8", name: "RC8", path: "demo-sub-rc8", at: now - 7 * 60)]
        n.skies = [WidgetPicture(id: "sky-demo", name: "Garden", path: "demo-sky", at: now - 90, rigs: ["rc8"])]
        return n
    }
}
