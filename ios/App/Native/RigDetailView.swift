// One rig: its level, the guide graph, the figures, the plan, the last sub and the sky picture.

import Charts
import SwiftUI

struct RigDetailView: View {
    @EnvironmentObject var feed: MonitorFeed
    let id: String
    @State private var skyFull = false
    @State private var subFull = false
    @Environment(\.horizontalSizeClass) private var sizeClass

    var body: some View {
        TimelineView(.periodic(from: .now, by: 1)) { _ in
            let now = feed.now
            if let rig = feed.rigs.first(where: { $0.id == id }) {
                let row = RowInfo(rig.state, beat: feed.heartbeat?.ts, now: now)
                let wide = sizeClass == .regular
                GeometryReader { geo in
                ScrollView {
                    VStack(alignment: .leading, spacing: 14) {
                        RigHead(rig: rig, row: row, now: now, wide: wide)
                        if wide {
                            WideDetail(rig: rig, now: now, size: geo.size, subFull: $subFull, skyFull: $skyFull)
                        } else {
                        // a phone on its side: the graph and the pictures next to each other
                        let sideways = geo.size.width > geo.size.height
                        let lay = sideways ? AnyLayout(HStackLayout(alignment: .top, spacing: 14)) : AnyLayout(VStackLayout(spacing: 14))
                        lay {
                        if let s = rig.state, s.isTracker {
                            TrackerCard(s: s, history: rig.history, now: now)
                        } else {
                            GuideGraph(history: rig.history, screen: rig.state?.screen)
                        }
                        let subURL = feed.subURL(rig), skyURL = feed.skyURL(rig)
                        if subURL != nil || skyURL != nil {      // both pictures side by side, tap for full screen
                            Card {
                                HStack(alignment: .top, spacing: 10) {
                                    if let url = subURL, let at = rig.subAt {
                                        PicTile(url: url, caption: "Last sub, \(elapsed(now - at)) ago",
                                                what: "Last sub picture, full screen") { subFull = true }
                                            .fullScreenCover(isPresented: $subFull) { SkyFullView(url: url) }
                                    }
                                    if let url = skyURL {
                                        PicTile(url: url, caption: skyCaption(rig.skyInfo, now: now),
                                                warn: rig.skyInfo?.ok == false,
                                                what: "All-sky picture, full screen") { skyFull = true }
                                            .fullScreenCover(isPresented: $skyFull) { SkyFullView(url: url) }
                                    }
                                }
                            }
                        }
                        }
                        if rig.state?.isTracker != true {
                            GuidingFacts(s: rig.state, now: now)
                        }
                        }
                    }
                    .padding(wide ? 24 : 16)
                    .dynamicTypeSize(...DynamicTypeSize.xLarge)   // larger text breaks the graph's header and the figures
                }
                }
                .background(Theme.bg)
                .title(rig.name)
            } else {
                ContentUnavailableView("Rig not found", systemImage: "scope")
            }
        }
        .navigationBarTitleDisplayMode(.inline)
    }
}

/// The rig's status in words, in its level's colour, beside the big figure; then the level and Arm / Disarm.
struct RigHead: View {
    var rig: RigEntry
    var row: RowInfo
    var now: Double
    var wide: Bool
    var body: some View {
        let armed = rig.state?.armed == true
        let level = ["ok": rig.state?.isTracker == true ? "OK" : "Within your levels",
                     "warn": "WARN", "alert": "ALERT", "fault": "NO DATA"][row.look] ?? (rig.state?.ended != nil ? "Done" : "Idle")
        let off = !armed && level == "Idle"         // disarmed mid-run: not idle
            && ["guiding", "dithering", "settling", "imaging"].contains(rig.state?.state ?? "")
        VStack(alignment: .leading, spacing: 8) {
            HStack(alignment: .firstTextBaseline, spacing: 10) {
                Text(StatusLine(row: row, state: rig.state, now: now).text)
                    .font(.system(size: wide ? 34 : 26, weight: .bold)).tracking(-0.4)
                    .foregroundStyle(color).lineLimit(2).minimumScaleFactor(0.75)
                    .accessibilityAddTraits(.isHeader)
                Spacer(minLength: 4)
                BigFigure(figure: row.figure, look: row.look, size: wide ? 60 : 34)
            }
            HStack(spacing: 10) {
                Text(off ? "Alerts off" : level + (rig.state == nil ? "" : armed ? " · alerts on" : " · alerts off"))
                    .font(.system(size: wide ? 18 : 16)).foregroundStyle(Theme.text2)
                Spacer(minLength: 4)
                ArmButton(rig: rig)
            }
        }
    }
    private var color: Color {
        switch row.look {
        case "ok": return Theme.greenLt
        case "warn": return Theme.amberLt
        case "alert", "fault": return Theme.night ? Theme.redLt : Theme.red
        default: return Theme.text
        }
    }
}

/// Arm or Disarm: turns the rig's alerts on or off in the monitor.
struct ArmButton: View {
    var rig: RigEntry
    @EnvironmentObject private var feed: MonitorFeed
    @State private var busy = false
    @State private var asking = false
    @State private var problem: String?
    var body: some View {
        let armed = rig.state?.armed == true
        Button {
            if armed { asking = true } else { send(true) }
        } label: {
            Text(armed ? "Disarm" : "Arm").font(.system(size: 16, weight: .semibold))
                .foregroundStyle(armed ? Theme.text : Theme.onAccent)
                .opacity(busy ? 0 : 1)
                .overlay { if busy { ProgressView().controlSize(.small) } }
                .padding(.horizontal, 20).frame(minHeight: 46)
                .background(armed ? Theme.row : Theme.accent, in: RoundedRectangle(cornerRadius: 12))
                .overlay(RoundedRectangle(cornerRadius: 12).strokeBorder(armed ? Theme.line : .clear, lineWidth: 1))
        }
        .buttonStyle(.plain)
        .disabled(busy || rig.state == nil)
        .opacity(rig.state == nil ? 0.42 : 1)
        .accessibilityHint(armed ? "Turns off alerts for this rig" : "Turns on alerts for this rig")
        .confirmationDialog("Turn off alerts for \(rig.name)?", isPresented: $asking, titleVisibility: .visible) {
            Button("Disarm", role: .destructive) { send(false) }
        } message: {
            Text("They come back on when guiding next starts. Nothing is sent to the rig.")
        }
        .alert("Couldn't change alerts", isPresented: Binding(get: { problem != nil }, set: { if !$0 { problem = nil } })) {
            Button("OK", role: .cancel) {}
        } message: { Text(problem ?? "") }
    }
    private func send(_ on: Bool) {
        busy = true
        Task {
            problem = await feed.setArmed(rig, on)
            busy = false
        }
    }
}

struct Card<Content: View>: View {
    var fill = false            // stretch to the height of its neighbours in a row
    @ViewBuilder var content: Content
    var body: some View {
        VStack(alignment: .leading, spacing: 10) { content }
            .padding(14)
            .frame(maxWidth: .infinity, maxHeight: fill ? .infinity : nil, alignment: .topLeading)
            .background(Theme.row, in: RoundedRectangle(cornerRadius: 14))
    }
}

/// The last 100 guide frames, RA and Dec, with dithers marked.
struct GuideGraph: View {
    var history: History?
    var screen: RigState.Screen? = nil
    var height: CGFloat = 170

    private func header(_ font: Font, peak: Bool = true) -> some View {
        HStack(spacing: 10) {
            Text("Last \(history?.ra.count ?? 0)").font(font).foregroundStyle(Theme.muted)
            Spacer(minLength: 4)
            Legend(color: Theme.ra, label: "RA", value: screen?.ra, font: font)
            Legend(color: Theme.dec, label: "Dec", value: screen?.dec, font: font)
            if peak, let p = screen?.peak {
                (Text("Peak ").foregroundStyle(Theme.muted) + Text(f2(p) + "″").foregroundStyle(Theme.text2))
                    .font(font.monospacedDigit()).fixedSize()
            }
        }
        .lineLimit(1)
    }

    var body: some View {
        Card {
            ViewThatFits(in: .horizontal) {     // a size smaller, all of it, where it doesn't fit
                header(.footnote)
                header(.caption)
                header(.caption, peak: false)
            }
            if let h = history, !h.ra.isEmpty {
                let n0 = h.n0 ?? 0
                let all = (h.ra + h.dec).compactMap { $0 }.map(abs)
                let lim = max(2, ((all.max() ?? 1) * 1.15).rounded(.up))
                Chart {
                    ForEach(h.dither, id: \.self) { d in
                        RectangleMark(xStart: .value("n", d), xEnd: .value("n", d + 4))
                            .foregroundStyle(Theme.dither)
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
                .frame(height: height)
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
    var value: Double? = nil
    var font: Font = .footnote
    var body: some View {
        HStack(spacing: 4) {
            Capsule().fill(color).frame(width: 12, height: 3)
            Text(label).font(font).foregroundStyle(Theme.muted)
            if let value {
                Text(f2(value) + "″").font(font.weight(.semibold).monospacedDigit()).foregroundStyle(color)
            }
        }
        .fixedSize()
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

/// A smaller figure for the three-column grid on the guiding screen.
struct MiniStat: View {
    var label: String
    var value: String
    var note: String? = nil
    var color: Color = Theme.text
    var lines = 1
    var body: some View {
        VStack(alignment: .leading, spacing: 1) {
            Text(label).font(.footnote).foregroundStyle(Theme.muted).lineLimit(1).minimumScaleFactor(0.8)
            Text(value).font(.headline.monospacedDigit()).foregroundStyle(color)
                .lineLimit(lines).minimumScaleFactor(0.7)
            if let note { Text(note).font(.footnote.monospacedDigit()).foregroundStyle(Theme.muted).lineLimit(1).minimumScaleFactor(0.8) }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}

/// Star mass, shortened: 643,732 → "644k", 1,250,000 → "1.25M".
private func mass(_ v: Double?) -> String {
    guard let v else { return "–" }
    if v >= 1_000_000 { return String(format: "%.2fM", v / 1_000_000) }
    if v >= 10_000 { return String(format: "%.0fk", v / 1000) }
    return Int(v).formatted()
}

private func f2(_ v: Double?) -> String { v.map { String(format: "%.2f", $0) } ?? "–" }

struct GuidingFacts: View {
    var s: RigState?
    var now: Double
    var fill = false
    var body: some View {
        let cols = Array(repeating: GridItem(.flexible(), alignment: .topLeading), count: 3)
        let th = s?.thresholds
        let fails = s?.settle_fails ?? 0
        Card(fill: fill) {
            LazyVGrid(columns: cols, alignment: .leading, spacing: 12) {
                MiniStat(label: "Alert figure", value: f2(s?.alert_total ?? s?.last_good_total) + "″",
                         note: th.map { "limits \(f2($0.warn)) / \(f2($0.alert))" })
                MiniStat(label: "SNR", value: s?.snr.map { String(format: "%.0f", $0) } ?? "–",
                         note: s?.snr_trend.flatMap { $0 == "steady" ? nil : $0 })
                MiniStat(label: "Star mass", value: mass(s?.star_mass))
                MiniStat(label: "Guiding for", value: s?.guiding_since.map { elapsed(now - $0) } ?? "–")
                MiniStat(label: "Dithers", value: s?.dithers.map(String.init) ?? "–",
                         note: fails > 0 ? "\(fails) failed" : nil, color: Theme.text)
                if let d = s?.dew {
                    MiniStat(label: "Dew", value: d.online == false ? "Offline"
                             : [d.spread.map { String(format: "%.1f°", $0) }, d.duty.map { String(format: "%.0f%%", $0) }]
                                .compactMap { $0 }.joined(separator: " "),
                             color: d.warn == true ? Theme.amberLt : Theme.text)
                } else {
                    MiniStat(label: "Failed settles", value: "\(fails)")
                }
            }
            if let a = s?.app, a.plan?.target != nil || a.filter != nil || a.last_af?.hfr != nil {
                Divider().overlay(Theme.line)
                LazyVGrid(columns: cols, alignment: .leading, spacing: 12) {
                    if let p = a.plan, let t = p.target {
                        MiniStat(label: (p.targets ?? 0) > 1 && a.source != "nina"
                                    ? "Target \(p.target_index ?? 1)/\(p.targets ?? 1)" : "Target", value: t, lines: 2)
                        if let total = p.target_total, total > 0 {
                            MiniStat(label: "Subs", value: "\(p.target_done ?? 0)/\(total)",
                                     note: p.total.map { "plan \(p.done ?? 0)/\($0)" })
                        } else {
                            MiniStat(label: "Subs tonight", value: "\(p.target_done ?? 0)",
                                     note: (p.targets ?? 0) > 1 ? "\(p.done ?? 0) in all" : nil)
                        }
                    }
                    if a.filter != nil || a.exposure_s != nil {
                        MiniStat(label: "Filter", value: a.filter ?? "–",
                                 note: a.exposure_s.map { String(format: "%.0f s subs", $0) })
                    }
                    if let lf = a.last_frame, lf.hfr != nil || lf.stars != nil {
                        MiniStat(label: lf.ts.map { "Last sub, \(elapsed(now - $0))" } ?? "Last sub",
                                 value: lf.hfr.map { String(format: "HFR %.2f", $0) } ?? "–",
                                 note: lf.stars.map { "\($0.formatted()) stars" })
                    }
                    if let af = a.last_af, let hfr = af.hfr {
                        MiniStat(label: "Last AF", value: String(format: "HFR %.2f", hfr),
                                 note: af.ts.map { elapsed(now - $0) + " ago" })
                    }
                }
            }
        }
    }
}

struct TrackerCard: View {
    var s: RigState
    var history: History?
    var now: Double
    var columns = 2
    var chartHeight: CGFloat = 120
    var body: some View {
        let t = s.tracker
        let cols = Array(repeating: GridItem(.flexible(), alignment: .leading), count: columns)
        Card {
            if columns > 2, let done = t?.frame, let total = t?.total, total > 0 {
                Text("This run").font(.footnote).foregroundStyle(Theme.muted)
                PlanBar(fraction: Double(done) / Double(total), label: "\(done)/\(total)", width: nil, height: 24)
                    .padding(.bottom, 6)
            }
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
                StarSizeChart(sizes: sizes).frame(height: chartHeight)
            }
        }
    }
}

/// A picture that opens full screen: the all-sky camera's, or the last sub's.
struct SkyCard: View {
    var url: URL
    var info: SkyInfo?
    var now: Double = 0
    var caption: String?
    var what = "All-sky picture, full screen"
    var open: () -> Void
    var body: some View {
        Card {
            Button(action: open) {
                // A fixed shape with a height cap, cropped to fill; tapping shows the whole picture.
                Color.black.aspectRatio(3 / 2, contentMode: .fit).frame(maxHeight: 300)
                    .overlay {
                        AsyncImage(url: url) { phase in
                            if let img = phase.image { img.resizable().scaledToFill().nightTint() }
                            else { ProgressView().tint(Theme.muted) }
                        }
                    }
                    .clipShape(RoundedRectangle(cornerRadius: 8))
                    .frame(maxWidth: .infinity)
            }
            .buttonStyle(.plain)
            .accessibilityLabel(what)
            if let caption {
                Text(caption).font(.footnote).foregroundStyle(Theme.muted)
            } else if info?.ok == false {
                Text("All-sky camera not answering").font(.footnote).foregroundStyle(Theme.amberLt)
            } else if let t = info?.image_ts ?? info?.ts {
                Text("Image \(elapsed(now - t)) old").font(.footnote).foregroundStyle(Theme.muted)
            }
        }
    }
}

func skyCaption(_ info: SkyInfo?, now: Double) -> String {
    if info?.ok == false { return "All-sky camera not answering" }
    if let t = info?.image_ts ?? info?.ts { return "Sky, \(elapsed(now - t)) old" }
    return "Sky"
}

/// A picture half the card wide in a 4:3 box, cropped to fill, with its caption under it.
struct PicTile: View {
    var url: URL
    var caption: String
    var warn = false
    var what: String
    var open: () -> Void
    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            Button(action: open) {
                Color.black.aspectRatio(4 / 3, contentMode: .fit)
                    .overlay {
                        AsyncImage(url: url) { phase in
                            if let img = phase.image { img.resizable().scaledToFill().nightTint() }    // cropped to the box; tap for the whole picture
                            else { ProgressView().tint(Theme.muted) }
                        }
                    }
                    .clipShape(RoundedRectangle(cornerRadius: 8))
            }
            .buttonStyle(.plain)
            .accessibilityLabel(what)
            Text(caption).font(.footnote).foregroundStyle(warn ? Theme.amberLt : Theme.muted).lineLimit(1)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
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
                img.resizable().scaledToFit().nightTint().scaleEffect(scale)
                    .gesture(MagnifyGesture().onChanged { scale = max(1, $0.magnification) }
                        .onEnded { _ in withAnimation { scale = 1 } })
            } placeholder: { ProgressView() }
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .onTapGesture { dismiss() }
            Button { dismiss() } label: {
                Image(systemName: "xmark.circle.fill").font(.title).foregroundStyle(Theme.text.opacity(0.8))
            }
            .padding()
            .accessibilityLabel("Close")
        }
    }
}

/// The tracker's star size, frame by frame (it grows when focus drifts or cloud comes over).
struct StarSizeChart: View {
    var sizes: [Double?]
    var axis = true
    var body: some View {
        let vals = sizes.compactMap { $0 }
        let lo = max(0, ((vals.min() ?? 0) * 0.85).rounded(.down)), hi = ((vals.max() ?? 1) * 1.15).rounded(.up)
        Chart {
            ForEach(Array(sizes.enumerated()), id: \.offset) { i, v in
                if let v {
                    LineMark(x: .value("frame", i + 1), y: .value("size", v))
                        .foregroundStyle(Theme.text2).interpolationMethod(.monotone)
                    PointMark(x: .value("frame", i + 1), y: .value("size", v))
                        .foregroundStyle(Theme.text2).symbolSize(14)
                }
            }
        }
        .chartYScale(domain: lo...max(hi, lo + 1))
        .chartXScale(domain: 1...max(2, sizes.count))
        .chartXAxis(.hidden)
        .chartYAxis {
            if axis {
                AxisMarks(position: .leading, values: .automatic(desiredCount: 3)) { v in
                    AxisGridLine().foregroundStyle(Theme.line)
                    AxisValueLabel { Text(String(format: "%g″", v.as(Double.self) ?? 0)).foregroundStyle(Theme.muted) }
                }
            }
        }
        .accessibilityLabel("Star size per frame")
    }
}

/// The last 10 minutes of the alert figure, with the rig's limits: the card under the guide graph on iPad.
struct TrendCard: View {
    var rig: RigEntry
    var body: some View {
        let th = rig.state?.thresholds
        Card(fill: true) {
            HStack {
                Text("Last 10 minutes")
                Spacer()
                if let w = th?.warn, let a = th?.alert {
                    Text(String(format: "warn %.2f″ · alert %.2f″", w, a)).monospacedDigit()
                }
            }
            .font(.footnote).foregroundStyle(Theme.muted)
            if let t = rig.trend {
                Sparkline(trend: t, warn: th?.warn, alert: th?.alert).frame(minHeight: 150, maxHeight: .infinity)
            } else {
                Text("No figures yet").font(.subheadline).foregroundStyle(Theme.muted)
                    .frame(maxWidth: .infinity, minHeight: 110)
            }
        }
    }
}

/// The rig screen on iPad: a tall guide graph, then the last 10 minutes and the figures side by side,
/// with the last sub and the sky beside them when the monitor has them.
struct WideDetail: View {
    @EnvironmentObject var feed: MonitorFeed
    var rig: RigEntry
    var now: Double
    var size: CGSize
    @Binding var subFull: Bool
    @Binding var skyFull: Bool

    var body: some View {
        let landscape = size.width > size.height
        let graphH = min(680, max(240, size.height - (landscape ? 470 : 430)))   // the graph takes what the rest leaves
        let subURL = feed.subURL(rig), skyURL = feed.skyURL(rig)
        let pics = subURL != nil || skyURL != nil
        if let s = rig.state, s.isTracker {
            if pics && landscape {
                HStack(alignment: .top, spacing: 16) {
                    TrackerCard(s: s, history: rig.history, now: now, columns: 3, chartHeight: max(240, size.height - 500))
                        .frame(maxWidth: .infinity)
                    pictures(subURL, skyURL, row: false).frame(width: size.width * 0.32)
                }
            } else if pics {
                pictures(subURL, skyURL, row: true)
                TrackerCard(s: s, history: rig.history, now: now, columns: 3, chartHeight: max(200, graphH - 380))
            } else {
                TrackerCard(s: s, history: rig.history, now: now, columns: 3, chartHeight: graphH)
            }
        } else if pics && landscape {
            // landscape: graph over the trend and figures, the last sub over the sky beside them
            HStack(alignment: .top, spacing: 16) {
                VStack(spacing: 16) {
                    GuideGraph(history: rig.history, screen: rig.state?.screen,
                               height: max(240, size.height - 520))
                    HStack(alignment: .top, spacing: 16) {
                        TrendCard(rig: rig).frame(maxWidth: .infinity)
                        GuidingFacts(s: rig.state, now: now, fill: true).frame(maxWidth: .infinity)
                    }
                    .fixedSize(horizontal: false, vertical: true)
                }
                .frame(maxWidth: .infinity)
                pictures(subURL, skyURL, row: false).frame(width: size.width * 0.30)
            }
        } else if pics {
            // portrait: graph, the two pictures side by side, then the trend and figures
            GuideGraph(history: rig.history, screen: rig.state?.screen,
                       height: max(240, size.height - 860))
            pictures(subURL, skyURL, row: true)
            if size.width < 640 {       // iPad mini beside the sidebar: side by side would cut the figures short
                GuidingFacts(s: rig.state, now: now)
                TrendCard(rig: rig)
            } else {
                HStack(alignment: .top, spacing: 16) {
                    TrendCard(rig: rig).frame(maxWidth: .infinity)
                    GuidingFacts(s: rig.state, now: now, fill: true).frame(maxWidth: .infinity)
                }
                .fixedSize(horizontal: false, vertical: true)
            }
        } else {
            GuideGraph(history: rig.history, screen: rig.state?.screen, height: graphH)
            HStack(alignment: .top, spacing: 16) {
                TrendCard(rig: rig).frame(maxWidth: .infinity)
                GuidingFacts(s: rig.state, now: now, fill: true).frame(maxWidth: .infinity)
            }
            .fixedSize(horizontal: false, vertical: true)
        }
    }

    /// The last sub over the sky picture, each tappable for full screen.
    private func pictures(_ subURL: URL?, _ skyURL: URL?, row: Bool) -> some View {
        Card {
            let layout = row ? AnyLayout(HStackLayout(alignment: .top, spacing: 16)) : AnyLayout(VStackLayout(spacing: 14))
            layout {
            if let url = subURL, let at = rig.subAt {
                PicTile(url: url, caption: "Last sub, \(elapsed(now - at)) ago", what: "Last sub picture, full screen") { subFull = true }
                    .fullScreenCover(isPresented: $subFull) { SkyFullView(url: url) }
            }
            if let url = skyURL {
                PicTile(url: url, caption: skyCaption(rig.skyInfo, now: now), warn: rig.skyInfo?.ok == false,
                        what: "All-sky picture, full screen") { skyFull = true }
                    .fullScreenCover(isPresented: $skyFull) { SkyFullView(url: url) }
            }
            }
        }
    }
}
