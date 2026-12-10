// Demo mode: four made-up rigs, sent as the same messages a real monitor sends, so every screen
// can be tried without a monitor (and App Review can see the app working).

import Foundation

@MainActor
final class DemoFeed {
    private let deliver: (Data) -> Void
    private var timer: Timer?
    private var n = 1000
    /// Rigs the viewer disarmed in the demo (the Arm button works there too, on the made-up rigs only).
    var disarmed: Set<String> = []
    private let began = Date().timeIntervalSince1970
    private var hist: [String: (ra: [Double], dec: [Double], dither: [Int], n0: Int)] = [:]
    private var trend: [String: [Double?]] = [:]

    private struct Rig {
        let id, name: String
        let sigma: Double          // per-axis guiding noise, arcsec
        let level, reason: String?
        let warn, alert: Double
    }
    private let guided = [
        Rig(id: "refractor", name: "Refractor", sigma: 0.40, level: "ok", reason: nil, warn: 0.8, alert: 1.2),
        Rig(id: "newtonian", name: "Newtonian", sigma: 0.95, level: "warn", reason: "RMS high", warn: 1.0, alert: 1.5),
        Rig(id: "rc8", name: "RC8", sigma: 0.55, level: "alert", reason: "Star lost", warn: 1.0, alert: 1.5),
    ]

    init(deliver: @escaping (Data) -> Void) { self.deliver = deliver }

    func start() {
        send(["t": "hello", "version": "demo",
              "rigs": (guided.map { ["id": $0.id, "name": $0.name] }) + [["id": "tracker", "name": "Tracker"]]])
        for r in guided {
            var ra: [Double] = [], dec: [Double] = []
            for _ in 0..<100 { ra.append(noise(r.sigma)); dec.append(noise(r.sigma * 0.8)) }
            hist[r.id] = (ra, dec, [n - 60], n - 100)
            trend[r.id] = (0..<30).map { i in i == 12 ? nil : max(0.2, r.sigma * 1.35 + noise(0.06)) }
        }
        // the tracker's star size per frame so far (the monitor sends this as the tracker's history)
        let sizes: [Any] = (0..<12).map { i in 7.4 + Double(i) * 0.03 + noise(0.12) }
        send(["t": "history", "rig": "tracker", "d": ["kind": "tracker", "size": sizes, "ra": [], "dec": [], "dither": []]])
        // pictures, from the app's own demo files (MonitorFeed.skyURL / subURL)
        let t = Date().timeIntervalSince1970
        for id in ["refractor", "newtonian", "rc8", "tracker"] {
            send(["t": "sky", "rig": id, "at": t - 90])
            send(["t": "sky_info", "rig": id, "d": ["ok": true, "image_ts": t - 90, "ts": t - 90, "cam": "demo", "name": "Garden"]])
        }
        for id in ["refractor", "newtonian", "rc8"] { send(["t": "sub", "rig": id, "at": t - 260]) }
        tick()
        timer = Timer.scheduledTimer(withTimeInterval: 2, repeats: true) { [weak self] _ in
            MainActor.assumeIsolated { self?.tick() }
        }
    }

    func stop() {
        timer?.invalidate()
        timer = nil
    }

    private func noise(_ s: Double) -> Double {
        // Roughly normal: the sum of three uniforms.
        (Double.random(in: -1...1) + Double.random(in: -1...1) + Double.random(in: -1...1)) * s
    }

    private func send(_ obj: [String: Any]) {
        if let d = try? JSONSerialization.data(withJSONObject: obj) { deliver(d) }
    }

    private func rms(_ a: ArraySlice<Double>) -> Double {
        guard !a.isEmpty else { return 0 }
        let m = a.reduce(0, +) / Double(a.count)
        return (a.map { ($0 - m) * ($0 - m) }.reduce(0, +) / Double(a.count)).squareRoot()
    }

    private func tick() {
        let now = Date().timeIntervalSince1970
        n += 1
        send(["t": "heartbeat", "d": ["ts": now, "version": "demo"]])
        for (k, r) in guided.enumerated() {
            var h = hist[r.id]!
            let lost = r.id == "rc8"
            if !lost {
                let f = (ra: noise(r.sigma), dec: noise(r.sigma * 0.8))
                h.ra.append(f.ra); h.dec.append(f.dec)
                if h.ra.count > 100 { h.ra.removeFirst(); h.dec.removeFirst(); h.n0 += 1 }
                send(["t": "frame", "rig": r.id, "d": ["n": n, "ra": f.ra, "dec": f.dec, "dither": false]])
            }
            hist[r.id] = h
            if n == 1001 || n % 30 == 0 {
                send(["t": "history", "rig": r.id,
                      "d": ["n0": h.n0, "ra": h.ra, "dec": h.dec, "dither": h.dither.filter { $0 >= h.n0 }]])
            }
            let ra = rms(h.ra.suffix(50)), dec = rms(h.dec.suffix(50))
            let total = (ra * ra + dec * dec).squareRoot()
            if n % 10 == 0, !lost {
                trend[r.id]!.removeFirst()
                trend[r.id]!.append(total)
            }
            send(["t": "trend", "rig": r.id, "d": ["step": 20, "total": trend[r.id]!.map { $0.map { $0 as Any } ?? NSNull() }]])
            var plan: Any = NSNull()
            if k == 0 {
                plan = ["link": "up", "activity": NSNull(), "filter": "Ha", "exposure_s": 300,
                        "plan": ["target": "NGC 7000", "target_done": 23, "target_total": 60, "done": 23, "total": 60,
                                 "target_index": 1, "targets": 1, "finished": false],
                        "last_af": ["ts": now - 1900, "ok": true, "hfr": 2.18]]
            } else if k == 1 {          // a N.I.N.A. rig through the Advanced API: no planned totals
                plan = ["source": "nina", "link": "up", "activity": NSNull(), "filter": "OIII", "exposure_s": 600,
                        "plan": ["target": "Veil Panel 2", "target_done": 14, "target_total": NSNull(), "done": 21,
                                 "total": NSNull(), "target_index": NSNull(), "targets": 2, "finished": false],
                        "last_frame": ["ts": now - 260, "hfr": 1.71, "stars": 5948],
                        "last_af": ["ts": now - 5200, "ok": true, "hfr": 1.46]]
            } else if k == 2 {          // an ASIAIR with a colour camera: no filter wheel
                plan = ["link": "up", "activity": NSNull(), "filter": NSNull(), "exposure_s": 180,
                        "plan": ["target": "Crescent Nebula", "target_done": 31, "target_total": 40, "done": 31, "total": 40,
                                 "target_index": 1, "targets": 1, "finished": false]]
            }
            let screen: [String: Any] = ["total": total, "ra": ra, "dec": dec,
                                         "peak": (h.ra.map(abs).max() ?? 0) * 1.2, "frames": h.ra.count]
            let dew: Any = k == 1 ? ["online": true, "spread": 3.4, "duty": 40, "warn": false] as [String: Any] : NSNull()
            var d: [String: Any] = ["v": 1, "ts": now, "name": r.name, "link": "up", "task": NSNull(), "armed": !disarmed.contains(r.id)]
            d["state"] = lost ? "star_lost" : "guiding"
            d["level"] = disarmed.contains(r.id) ? "idle" : r.level ?? "ok"
            d["reason"] = r.reason == nil ? NSNull() : (lost ? "star_lost" : "rms_high") as Any
            d["reason_text"] = r.reason ?? NSNull() as Any
            d["since"] = began - (lost ? 40 : 7400 + Double(k) * 1300)
            d["screen"] = screen
            d["alert_total"] = total
            d["last_good_total"] = total
            d["thresholds"] = ["warn": r.warn, "alert": r.alert]
            d["snr"] = lost ? 0 : 44 + Double(k)
            d["star_mass"] = 9100 - k * 400
            d["hfd"] = 2.3 + Double(k) * 0.2
            d["last_frame_ts"] = lost ? began - 40 : now - 1
            d["guiding_since"] = began - 7600 - Double(k) * 1300
            d["dithers"] = 7 + k
            d["settle_fails"] = 0
            d["ended"] = NSNull()
            d["app"] = plan
            d["dew"] = dew
            send(["t": "state", "rig": r.id, "d": d])
        }
        let frame = 12 + Int(now - began) / 120
        send(["t": "state", "rig": "tracker", "d": [
            "v": 1, "ts": now, "name": "Tracker", "kind": "tracker", "link": "up", "state": "imaging",
            "level": disarmed.contains("tracker") ? "idle" : "ok", "armed": !disarmed.contains("tracker"), "since": began - 1500, "guiding_since": began - 1500,
            "tracker": ["state_text": "Exposing", "frame": min(frame, 40), "total": 40, "remaining_s": 3360,
                        "star_size": 7.8, "stars": 412, "dithers": 11],
        ]])
    }
}
