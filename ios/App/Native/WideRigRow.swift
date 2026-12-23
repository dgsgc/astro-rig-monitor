// iPad (and other wide windows): the rigs as a dashboard, like the web page on a desktop.
// Two cards across (four rigs = 2 × 2), filling the screen; each card's text and figure grow with it.
// A card, top to bottom: name and state beside the big figure, the last sub (when the monitor has one),
// the last 10 minutes with its limits, the plan, and a line of figures. The all-sky pictures are above
// the grid, each camera once (SkyStrip), so rigs that share a camera don't repeat it.

import SwiftUI

struct RigGrid: View {
    @EnvironmentObject var feed: MonitorFeed
    var now: Double
    var height: CGFloat         // what the grid may fill
    var width: CGFloat          // the grid's width
    @Environment(\.selectRig) private var selectRig

    /// The shortest a card can be and still show everything (header, picture, last 10 minutes, plan, figures).
    /// Below this the grid scrolls instead of cutting the bottom off (iPad mini on its side, iPhone Duo open).
    static let minCard: CGFloat = 380
    /// Narrower than this, two cards side by side cut off names and figures: one card per row instead
    /// (iPhone Duo open or half open, beside the sidebar).
    static let minCardWidth: CGFloat = 340

    var body: some View {
        let n = feed.rigs.count
        let gap: CGFloat = 16
        let across = (width - gap) / 2 >= Self.minCardWidth ? 2 : 1
        let rows = max(1, Int(ceil(Double(n) / Double(across))))
        let h = across == 1 ? Self.minCard
                            : max(Self.minCard, (height - gap * CGFloat(rows - 1)) / CGFloat(rows))
        LazyVGrid(columns: Array(repeating: GridItem(.flexible(), spacing: gap), count: across), spacing: gap) {
            ForEach(feed.rigs) { rig in
                Group {
                    if let selectRig {          // the sidebar is showing: pick the rig there
                        Button { selectRig(rig.id) } label: {
                            GridRigCard(rig: rig, beat: feed.heartbeat?.ts, now: now, height: h)
                        }
                    } else {
                        NavigationLink(value: rig.id) {
                            GridRigCard(rig: rig, beat: feed.heartbeat?.ts, now: now, height: h)
                        }
                    }
                }
                .buttonStyle(.plain)
                .hoverEffect(.highlight)
                .rigContextMenu(rig)
            }
        }
    }
}

struct GridRigCard: View {
    @EnvironmentObject var feed: MonitorFeed
    var rig: RigEntry
    var beat: Double?
    var now: Double
    var height: CGFloat

    private func clamp(_ lo: CGFloat, _ v: CGFloat, _ hi: CGFloat) -> CGFloat { min(hi, max(lo, v)) }

    var body: some View {
        let row = RowInfo(rig.state, beat: beat, now: now)
        let s = rig.state
        let tracker = s?.isTracker ?? false
        let sub = feed.subURL(rig)     // the card's picture (the sky is in the strip above the grid)
        let sky = sub
        let h = height
        GeometryReader { g in
            let w = g.size.width
            let pad = clamp(16, w * 0.04, 28)
            HStack(spacing: 0) {
                Rectangle().fill(Theme.stripe(row.look)).frame(width: 8)
                VStack(alignment: .leading, spacing: clamp(8, h * 0.025, 16)) {
                    // name and state, with the big figure beside them
                    HStack(alignment: .top, spacing: 12) {
                        VStack(alignment: .leading, spacing: 4) {
                            Text(rig.name)
                                .font(.system(size: clamp(22, min(h * 0.06, w * 0.06), 36), weight: .bold))
                                .foregroundStyle(Theme.text).lineLimit(1).minimumScaleFactor(0.7)
                            StatusLine(row: row, state: s, now: now)
                        }
                        Spacer(minLength: 8)
                        BigFigure(figure: row.figure, look: row.look,
                                  size: row.figure?.contains("/") == true
                                    ? clamp(30, min(h * 0.08, w * 0.08), 64)      // a tracker's frame count: smaller than an RMS figure
                                    : clamp(44, min(h * 0.14, w * 0.17), 120))
                    }
                    // the last sub, whole, when the monitor has one: beside the last 10 minutes when the
                    // card is wider than tall (an iPad on its side), above it otherwise
                    let side = w > h * 1.1 && sub != nil && !tracker
                    let mid = side ? AnyLayout(HStackLayout(alignment: .top, spacing: 14))
                                   : AnyLayout(VStackLayout(alignment: .leading, spacing: clamp(8, h * 0.025, 16)))
                    mid {
                    if let sub, let at = rig.subAt {
                        CardPicture(url: sub, caption: "Last sub, \(elapsed(now - at)) ago")
                            .frame(width: side ? (w - 8 - pad * 2) * 0.45 : nil)
                            .frame(maxHeight: .infinity)
                            .accessibilityHidden(true)
                    }
                    // the last 10 minutes
                    if let t = rig.trend, !tracker {
                        VStack(alignment: .leading, spacing: 4) {
                            HStack {
                                Text("Last 10 minutes")
                                Spacer()
                                if let th = s?.thresholds, let wv = th.warn, let a = th.alert {
                                    Text(String(format: "warn %.2f″ · alert %.2f″", wv, a)).monospacedDigit()
                                }
                            }
                            .font(.footnote).foregroundStyle(Theme.muted)
                            Sparkline(trend: t, warn: s?.thresholds?.warn, alert: s?.thresholds?.alert)
                                .frame(minHeight: clamp(44, h * 0.12, 160),
                                       maxHeight: sky == nil || side ? .infinity : clamp(44, h * 0.12, 160))
                        }
                        .frame(maxHeight: sky == nil || side ? .infinity : nil)
                    } else if tracker, sky == nil {
                        // no picture: the run's progress and its star size per frame fill the card
                        VStack(alignment: .leading, spacing: 6) {
                            if let tr = s?.tracker, let done = tr.frame, let total = tr.total, total > 0 {
                                Text("This run").font(.footnote).foregroundStyle(Theme.muted)
                                PlanBar(fraction: Double(done) / Double(total), label: "\(done)/\(total)", width: nil, height: 22)
                                    .padding(.bottom, 8)
                            }
                            if let sizes = rig.history?.size, sizes.contains(where: { $0 != nil }) {
                                Text("Star size per frame").font(.footnote).foregroundStyle(Theme.muted)
                                StarSizeChart(sizes: sizes, axis: false).frame(maxHeight: .infinity)
                            } else {
                                Spacer(minLength: 0)
                            }
                        }
                        .frame(maxHeight: .infinity, alignment: .top)
                    }
                    }
                    // the plan, and the figures behind the big one
                    Group {
                        if let s, tracker {
                            TrackerFacts(s: s)
                        } else if let target = s?.planTarget {
                            VStack(alignment: .leading, spacing: 4) {
                                Text(target).foregroundStyle(Theme.text).lineLimit(1).truncationMode(.middle)
                                planLine(s)
                            }
                        }
                    }
                    .font(.system(size: clamp(15, h * 0.035, 20)))
                    if !tracker, let sc = s?.screen, row.look != "fault" {
                        more(sc, s).font(.system(size: clamp(14, h * 0.03, 18)).monospacedDigit())
                    }
                }
                .padding(pad)
                .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
            }
        }
        .frame(height: h)
        .background(row.look == "alert" ? Theme.rowAlert : Theme.row)
        .clipShape(RoundedRectangle(cornerRadius: 14))
        .contentShape(RoundedRectangle(cornerRadius: 14))
        .accessibilityElement(children: .combine)
        .dynamicTypeSize(...DynamicTypeSize.xLarge)
    }

    /// The desktop page's extra line: RA, Dec, peak, SNR and star size, as far as they fit.
    private func more(_ sc: RigState.Screen, _ s: RigState?) -> some View {
        let ra = Fact2(label: "RA", value: sc.ra.map { String(format: "%.2f", $0) }, color: Theme.ra)
        let dec = Fact2(label: "Dec", value: sc.dec.map { String(format: "%.2f", $0) }, color: Theme.dec)
        let peak = Fact2(label: "Peak", value: sc.peak.map { String(format: "%.2f", $0) }, color: Theme.text2)
        let snr = Fact2(label: "SNR", value: s?.snr.map { String(format: "%.0f", $0) }, color: Theme.text2)
        let hfd = Fact2(label: "HFD", value: s?.hfd.map { String(format: "%.1f", $0) }, color: Theme.text2)
        return ViewThatFits(in: .horizontal) {
            HStack(spacing: 16) { ra; dec; peak; snr; hfd }
            HStack(spacing: 14) { ra; dec; peak; snr }
            HStack(spacing: 12) { ra; dec; snr }
            HStack(spacing: 12) { ra; dec }
        }
    }

    @ViewBuilder private func planLine(_ s: RigState?) -> some View {
        if let f = s?.planFraction, let p = s?.app?.plan {
            HStack(spacing: 8) {
                Group {
                    if let filter = s?.app?.filter { FilterLabel(text: filter) } else { Text("Subs") }
                }
                .lineLimit(1).foregroundStyle(Theme.text2).fixedSize()
                PlanBar(fraction: f, label: "\(p.target_done ?? 0)/\(p.target_total ?? 0)")
                    .frame(maxWidth: 220)
            }
            .monospacedDigit()
        } else if let p = s?.planProgress {
            Group {
                if s?.app?.filter != nil { FilterLabel(text: p) } else { Text(p) }
            }
            .lineLimit(1).foregroundStyle(Theme.text2)
        }
    }
}

/// Like Fact, but takes its size from the surrounding font.
private struct Fact2: View {
    var label: String
    var value: String?
    var color: Color
    var body: some View {
        (Text(label + " ").foregroundStyle(Theme.muted) + Text(value ?? "–").foregroundStyle(color))
            .lineLimit(1).fixedSize()
    }
}

/// A picture cropped to fill its box (tap for the whole picture), with its caption over the bottom.
struct CardPicture: View {
    var url: URL
    var caption: String
    var body: some View {
        Color.black
            .overlay {
                AsyncImage(url: url) { phase in
                    if let img = phase.image { img.resizable().scaledToFill().nightTint() }
                    else { ProgressView().tint(Theme.muted) }
                }
            }
            .clipped()
            .overlay(alignment: .bottomLeading) {
                Text(caption).font(.footnote).lineLimit(1)
                    .foregroundStyle(Theme.pic)
                    .padding(.horizontal, 8).padding(.vertical, 3)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .background(LinearGradient(colors: [.clear, .black.opacity(0.7)], startPoint: .top, endPoint: .bottom))
            }
            .clipShape(RoundedRectangle(cornerRadius: 8))
    }
}

/// iPad: each all-sky camera once, above the rig grid. Tap one for the picture full screen.
struct SkyStrip: View {
    @EnvironmentObject var feed: MonitorFeed
    var now: Double
    @State private var full: URL?

    var body: some View {
        let cams = feed.skyCams()
        if !cams.isEmpty {
            HStack(spacing: 12) {
                ForEach(cams) { cam in
                    Button { full = feed.skyURL(cam.rig) } label: {
                        HStack(spacing: 10) {
                            Color.black
                                .overlay {
                                    if let u = feed.skyURL(cam.rig, large: false) {
                                        AsyncImage(url: u) { p in
                                            if let img = p.image { img.resizable().scaledToFill().nightTint() } else { Color.black }
                                        }
                                    }
                                }
                                .frame(width: 84, height: 63)
                                .clipShape(RoundedRectangle(cornerRadius: 8))
                            VStack(alignment: .leading, spacing: 2) {
                                Text(cam.name).font(.headline).foregroundStyle(Theme.text).lineLimit(1)
                                Text(skyCaption(cam.rig.skyInfo, now: now)).font(.footnote)
                                    .foregroundStyle(cam.rig.skyInfo?.ok == false ? Theme.amber : Theme.muted).lineLimit(1)
                            }
                            Spacer(minLength: 0)
                        }
                        .padding(5).padding(.trailing, 8)
                        .frame(maxWidth: 300)
                        .background(Theme.row)
                        .clipShape(RoundedRectangle(cornerRadius: 12))
                    }
                    .buttonStyle(.plain)
                    .hoverEffect(.highlight)
                    .accessibilityLabel("\(cam.name) all-sky picture, for \(cam.rigNames.joined(separator: ", "))")
                }
                Spacer(minLength: 0)
            }
            .fullScreenCover(item: $full) { SkyFullView(url: $0) }
        }
    }
}
