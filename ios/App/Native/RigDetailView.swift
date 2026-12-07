// One rig: its level, the guide graph, the figures, the plan and the sky picture.

import Charts
import SwiftUI

struct RigDetailView: View {
    @EnvironmentObject var feed: MonitorFeed
    let id: String
    @State private var skyFull = false

    var body: some View {
        TimelineView(.periodic(from: .now, by: 1)) { _ in
            let now = feed.now
            if let rig = feed.rigs.first(where: { $0.id == id }) {
                let row = RowInfo(rig.state, beat: feed.heartbeat?.ts, now: now)
                ScrollView {
                    VStack(alignment: .leading, spacing: 14) {
                        HStack(spacing: 12) {
                            LevelBadge(look: row.look)
                            StatusLine(row: row, state: rig.state, now: now).font(.body)
                            Spacer()
                            BigFigure(figure: row.figure, look: row.look, size: 34)
                        }
                        if let s = rig.state, s.isTracker {
                            TrackerCard(s: s, history: rig.history, now: now)
                        } else {
                            GuideGraph(history: rig.history)
                            GuidingFacts(s: rig.state, now: now)
                        }
                        if let url = feed.skyURL(rig) {
                            SkyCard(url: url, info: rig.skyInfo, now: now) { skyFull = true }
                                .fullScreenCover(isPresented: $skyFull) { SkyFullView(url: url) }
                        }
                    }
                    .padding(16)
                }
                .background(Theme.bg)
                .navigationTitle(rig.name)
            } else {
                ContentUnavailableView("Rig not found", systemImage: "scope")
            }
        }
        .navigationBarTitleDisplayMode(.inline)
    }
}

struct LevelBadge: View {
    var look: String
    var body: some View {
        let label = ["ok": "OK", "warn": "WARN", "alert": "ALERT", "fault": "NO DATA"][look] ?? "IDLE"
        Text(label)
            .font(.caption.weight(.heavy)).tracking(1)
            .padding(.horizontal, 10).padding(.vertical, 5)
            .foregroundStyle(look == "warn" ? Color.black.opacity(0.8) : .white)
            .background(Theme.stripe(look), in: RoundedRectangle(cornerRadius: 6))
    }
}

struct Card<Content: View>: View {
    @ViewBuilder var content: Content
    var body: some View {
        VStack(alignment: .leading, spacing: 10) { content }
            .padding(14)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(Theme.row, in: RoundedRectangle(cornerRadius: 12))
    }
}

/// The last 100 guide frames, RA and Dec, with dithers marked.
struct GuideGraph: View {
    var history: History?
    var body: some View {
        Card {
            HStack {
                Text("Last \(history?.ra.count ?? 0) frames").font(.footnote).foregroundStyle(Theme.muted)
                Spacer()
                Legend(color: Theme.ra, label: "RA")
                Legend(color: Theme.dec, label: "Dec")
            }
            if let h = history, !h.ra.isEmpty {
                let n0 = h.n0 ?? 0
                let all = (h.ra + h.dec).compactMap { $0 }.map(abs)
                let lim = max(2, ((all.max() ?? 1) * 1.15).rounded(.up))
                Chart {
                    ForEach(h.dither, id: \.self) { d in
                        RectangleMark(xStart: .value("n", d), xEnd: .value("n", d + 4))
                            .foregroundStyle(Color.white.opacity(0.08))
                    }
                    RuleMark(y: .value("zero", 0)).foregroundStyle(Theme.line)
                    ForEach(Array(h.ra.enumerated()), id: \.offset) { i, v in
                        if let v {
                            LineMark(x: .value("n", n0 + i), y: .value("RA", v), series: .value("axis", "RA"))
                                .foregroundStyle(Theme.ra).lineStyle(StrokeStyle(lineWidth: 1.4))
                        }
                    }
                    ForEach(Array(h.dec.enumerated()), id: \.offset) { i, v in
                        if let v {
                            LineMark(x: .value("n", n0 + i), y: .value("Dec", v), series: .value("axis", "Dec"))
                                .foregroundStyle(Theme.dec).lineStyle(StrokeStyle(lineWidth: 1.4))
                        }
                    }
                }
                .chartXScale(domain: n0...(n0 + max(99, h.ra.count - 1)))
                .chartYScale(domain: -lim...lim)
                .chartXAxis(.hidden)
                .chartYAxis {
                    AxisMarks(position: .leading, values: [-lim, -lim / 2, 0, lim / 2, lim]) { v in
                        AxisGridLine().foregroundStyle(Theme.line)
                        AxisValueLabel { Text(String(format: "%g", v.as(Double.self) ?? 0)).foregroundStyle(Theme.muted) }
                    }
                }
                .frame(height: 200)
                .accessibilityLabel("Guide graph")
            } else {
                Text("No guide frames yet").font(.subheadline).foregroundStyle(Theme.muted)
                    .frame(maxWidth: .infinity, minHeight: 120)
            }
        }
    }
}

struct Legend: View {
    var color: Color
    var label: String
    var body: some View {
        HStack(spacing: 4) {
            Capsule().fill(color).frame(width: 12, height: 3)
            Text(label).font(.footnote).foregroundStyle(Theme.muted)
        }
    }
}

struct Stat: View {
    var label: String
    var value: String
    var unit: String? = nil
    var note: String? = nil
    var color: Color = Theme.text
    var body: some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(label).font(.footnote).foregroundStyle(Theme.muted)
            HStack(alignment: .firstTextBaseline, spacing: 3) {
                Text(value).font(.title3.weight(.semibold).monospacedDigit()).foregroundStyle(color)
                if let unit { Text(unit).font(.footnote).foregroundStyle(Theme.muted) }
                if let note { Text(note).font(.footnote).foregroundStyle(Theme.muted) }
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}

private func f2(_ v: Double?) -> String { v.map { String(format: "%.2f", $0) } ?? "–" }

struct GuidingFacts: View {
    var s: RigState?
    var now: Double
    var body: some View {
        let cols = [GridItem(.flexible(), alignment: .leading), GridItem(.flexible(), alignment: .leading)]
        Card {
            LazyVGrid(columns: cols, alignment: .leading, spacing: 14) {
                Stat(label: "Total RMS", value: f2(s?.screen?.total), unit: "″")
                Stat(label: "RA", value: f2(s?.screen?.ra), unit: "″", color: Theme.ra)
                Stat(label: "Dec", value: f2(s?.screen?.dec), unit: "″", color: Theme.dec)
                Stat(label: "Peak", value: f2(s?.screen?.peak), unit: "″")
                Stat(label: "Alert figure", value: f2(s?.alert_total ?? s?.last_good_total), unit: "″")
                Stat(label: "Warn / alert", value: "\(f2(s?.thresholds?.warn)) / \(f2(s?.thresholds?.alert))", unit: "″")
                Stat(label: "SNR", value: s?.snr.map { String(format: "%.0f", $0) } ?? "–")
                Stat(label: "Star mass", value: s?.star_mass.map { Int($0).formatted() } ?? "–")
                Stat(label: "Guiding for", value: s?.guiding_since.map { elapsed(now - $0) } ?? "–")
                Stat(label: "Dithers", value: s?.dithers.map(String.init) ?? "–")
                Stat(label: "Failed settles", value: s?.settle_fails.map(String.init) ?? "–")
                Stat(label: "Alerts", value: s?.armed == true ? "Armed" : "Disarmed")
                if let p = s?.app?.plan, let t = p.target {
                    Stat(label: "Target", value: t,
                         note: (p.targets ?? 0) > 1 ? "\(p.target_index ?? 1)/\(p.targets ?? 1)" : nil)
                    Stat(label: "Sub", value: "\(p.target_done ?? 0)/\(p.target_total ?? 0)",
                         note: p.total.map { "plan \(p.done ?? 0)/\($0)" })
                }
                if let a = s?.app, a.filter != nil || a.exposure_s != nil {
                    Stat(label: "Filter · exposure",
                         value: [a.filter, a.exposure_s.map { String(format: "%.0f s", $0) }].compactMap { $0 }.joined(separator: " · "))
                }
                if let af = s?.app?.last_af, let hfr = af.hfr {
                    Stat(label: "Last autofocus", value: String(format: "HFR %.2f", hfr),
                         note: af.ts.map { elapsed(now - $0) + " ago" })
                }
                if let d = s?.dew {
                    Stat(label: "Dew", value: d.online == false ? "Offline"
                         : [d.spread.map { String(format: "%.1f°", $0) }, d.duty.map { String(format: "%.0f%%", $0) }]
                            .compactMap { $0 }.joined(separator: " · "),
                         color: d.warn == true ? Theme.amberLt : Theme.text)
                }
            }
        }
    }
}

struct TrackerCard: View {
    var s: RigState
    var history: History?
    var now: Double
    var body: some View {
        let t = s.tracker
        let cols = [GridItem(.flexible(), alignment: .leading), GridItem(.flexible(), alignment: .leading)]
        Card {
            LazyVGrid(columns: cols, alignment: .leading, spacing: 14) {
                Stat(label: "Camera", value: t?.state_text ?? RowInfo.labels[s.state ?? ""] ?? "–")
                Stat(label: "Frames", value: "\(t?.frame ?? 0)/\(t?.total ?? 0)")
                Stat(label: "Time left", value: t?.remaining_s.map(elapsed) ?? "–")
                Stat(label: "Running for", value: s.guiding_since.map { elapsed(now - $0) } ?? "–")
                Stat(label: "Star size", value: t?.star_size.map { String(format: "%.1f", $0) } ?? "–", unit: "″")
                Stat(label: "Stars", value: t?.stars.map(String.init) ?? "–")
                if let p = t?.plan {
                    Stat(label: "Mosaic", value: p, note: t?.panel.map { "panel \($0)/\(t?.panels ?? 0)" })
                }
                if let e = t?.error { Stat(label: "Error", value: e, color: Theme.redLt) }
            }
        }
        if let sizes = history?.size, sizes.contains(where: { $0 != nil }) {
            Card {
                Text("Star size per frame").font(.footnote).foregroundStyle(Theme.muted)
                Chart {
                    ForEach(Array(sizes.enumerated()), id: \.offset) { i, v in
                        if let v {
                            LineMark(x: .value("frame", i), y: .value("size", v)).foregroundStyle(Theme.text2)
                        }
                    }
                }
                .chartXAxis(.hidden)
                .frame(height: 120)
            }
        }
    }
}

struct SkyCard: View {
    var url: URL
    var info: SkyInfo?
    var now: Double
    var open: () -> Void
    var body: some View {
        Card {
            Button(action: open) {
                AsyncImage(url: url) { phase in
                    if let img = phase.image {
                        img.resizable().scaledToFit()
                    } else {
                        Rectangle().fill(Color.black).aspectRatio(16 / 11, contentMode: .fit)
                            .overlay(ProgressView().tint(Theme.muted))
                    }
                }
                .clipShape(RoundedRectangle(cornerRadius: 8))
            }
            .buttonStyle(.plain)
            .accessibilityLabel("All-sky picture, full screen")
            if info?.ok == false {
                Text("Sky camera not answering").font(.footnote).foregroundStyle(Theme.amberLt)
            } else if let t = info?.image_ts ?? info?.ts {
                Text("Image \(elapsed(now - t)) old").font(.footnote).foregroundStyle(Theme.muted)
            }
        }
    }
}

struct SkyFullView: View {
    var url: URL
    @Environment(\.dismiss) private var dismiss
    @State private var scale: CGFloat = 1
    var body: some View {
        ZStack(alignment: .topTrailing) {
            Color.black.ignoresSafeArea()
            AsyncImage(url: url) { img in
                img.resizable().scaledToFit().scaleEffect(scale)
                    .gesture(MagnifyGesture().onChanged { scale = max(1, $0.magnification) }
                        .onEnded { _ in withAnimation { scale = 1 } })
            } placeholder: { ProgressView() }
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .onTapGesture { dismiss() }
            Button { dismiss() } label: {
                Image(systemName: "xmark.circle.fill").font(.title).foregroundStyle(.white.opacity(0.7))
            }
            .padding()
            .accessibilityLabel("Close")
        }
    }
}
