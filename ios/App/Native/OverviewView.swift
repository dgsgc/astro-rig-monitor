// The main screen: a card per rig, as on the web page, drawn natively.

import Charts
import SwiftUI

struct OverviewView: View {
    @EnvironmentObject var feed: MonitorFeed
    var openSettings: () -> Void
    @State private var labelWidth: CGFloat? = nil      // widest filter / "Subs" label showing, so bars line up
    @Environment(\.horizontalSizeClass) private var width

    var body: some View {
        TimelineView(.periodic(from: .now, by: 1)) { _ in
            let now = feed.now
            GeometryReader { geo in
            ScrollView {
                VStack(spacing: 12) {
                    if feed.showsDemo { DemoBanner(openSettings: openSettings) }
                    if case .failed(let why) = feed.link, feed.rigs.isEmpty {
                        ProblemView(text: why, openSettings: openSettings)
                    } else if feed.rigs.isEmpty {
                        ProgressView("Connecting to the monitor…").tint(Theme.muted)
                            .foregroundStyle(Theme.muted).padding(.top, 60)
                    }
                    if width == .regular {      // iPad: 2 × 2 dashboard filling the screen, like the web page on a desktop
                        let strip: CGFloat = feed.skyCams().isEmpty ? 0 : 85
                        SkyStrip(now: now)
                        RigGrid(now: now, height: geo.size.height - 80 - strip - (feed.showsDemo ? 70 : 0), width: geo.size.width - 48)
                    } else {
                        // phone: one card per row; on its side, two across so the rows aren't mostly empty
                        let across = geo.size.width > geo.size.height ? 2 : 1
                        LazyVGrid(columns: Array(repeating: GridItem(.flexible(), spacing: 12), count: across), spacing: 12) {
                            ForEach(feed.rigs) { rig in
                                NavigationLink(value: rig.id) {
                                    RigCard(rig: rig, beat: feed.heartbeat?.ts, now: now, labelWidth: labelWidth)
                                        .frame(maxHeight: .infinity)
                                }
                                .buttonStyle(.plain)
                                .rigContextMenu(rig)
                            }
                        }
                    }
                    if !feed.rigs.isEmpty {
                        Footer(version: MonitorFeed.screenshotMode && feed.isDemo ? "1.0.8" : feed.version)
                    }
                }
                .padding(.horizontal, width == .regular ? 24 : 16)
                .padding(.bottom, 24)
                .onPreferenceChange(LabelWidthKey.self) { w in labelWidth = w > 0 ? ceil(w) : nil }
            }
            .refreshable { NotificationCenter.default.post(name: .armRefresh, object: nil) }
            }
        }
        .background(Theme.bg)
    }
}

struct RigCard: View {
    var rig: RigEntry
    var beat: Double?
    var now: Double
    var labelWidth: CGFloat? = nil

    var body: some View {
        let row = RowInfo(rig.state, beat: beat, now: now)
        let s = rig.state
        HStack(spacing: 0) {
            Rectangle().fill(Theme.stripe(row.look)).frame(width: 6)
            VStack(alignment: .leading, spacing: 8) {
            HStack(alignment: .top, spacing: 8) {
                VStack(alignment: .leading, spacing: 5) {
                    Text(rig.name).font(.title3.weight(.bold)).foregroundStyle(Theme.text).lineLimit(1)
                    StatusLine(row: row, state: s, now: now)
                    if let s, s.isTracker {
                        TrackerFacts(s: s)
                    } else if let target = s?.planTarget {     // what's being imaged and how far along
                        Spacer(minLength: 0)                        // target and progress sit at the bottom, level with RA/Dec
                        VStack(alignment: .leading, spacing: 4) {   // target and its progress kept together
                        Text(target).lineLimit(1).truncationMode(.middle).foregroundStyle(Theme.text)
                            .font(.subheadline)
                        Group {
                            if let f = s?.planFraction, let p = s?.app?.plan {      // ASIAIR plan: a bar
                                HStack(spacing: 8) {
                                    // the filter, or "Subs" without a wheel, so the bar reads as frames taken
                                    Group {
                                        if let filter = s?.app?.filter { FilterLabel(text: filter) } else { Text("Subs") }
                                    }
                                    .lineLimit(1).foregroundStyle(Theme.text2)
                                    .fixedSize()
                                    .background(GeometryReader { g in
                                        Color.clear.preference(key: LabelWidthKey.self, value: g.size.width)
                                    })
                                    .frame(width: labelWidth, alignment: .leading)  // as wide as the widest, so bars line up
                                    PlanBar(fraction: f, label: "\(p.target_done ?? 0)/\(p.target_total ?? 0)")
                                }
                            } else if let p = s?.planProgress {                         // N.I.N.A.: no planned total
                                Group {
                                    if s?.app?.filter != nil { FilterLabel(text: p) } else { Text(p) }
                                }
                                .lineLimit(1).foregroundStyle(Theme.text2)
                            }
                        }
                        .font(.subheadline.monospacedDigit())
                        }
                    }
                }
                .frame(maxHeight: .infinity, alignment: .top)
                Spacer(minLength: 4)
                VStack(alignment: .trailing, spacing: 2) {
                    BigFigure(figure: row.figure, look: row.look, size: 40)
                    if let t = rig.trend, !(s?.isTracker ?? false) {
                        Sparkline(trend: t, warn: s?.thresholds?.warn, alert: s?.thresholds?.alert)
                            .frame(width: 130, height: 30)
                    }
                    if let sc = s?.screen, row.look != "fault", !(s?.isTracker ?? false) {
                        HStack(spacing: 10) {     // under the graph
                            Fact(label: "RA", value: sc.ra.map { String(format: "%.2f", $0) }, color: Theme.ra)
                            Fact(label: "Dec", value: sc.dec.map { String(format: "%.2f", $0) }, color: Theme.dec)
                        }
                    }
                }
                .layoutPriority(1)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .fixedSize(horizontal: false, vertical: true)           // both columns as tall as the taller one
            }
            .padding(.vertical, 14)
            .padding(.leading, 14)
            .padding(.trailing, 16)
        }
        .background(row.look == "alert" ? Theme.rowAlert : Theme.row)
        .clipShape(RoundedRectangle(cornerRadius: 14))
        .contentShape(RoundedRectangle(cornerRadius: 14))
        .accessibilityElement(children: .combine)
        .dynamicTypeSize(...DynamicTypeSize.xLarge)     // bigger text would push the row off the screen
    }
}

/// "Guiding · 5 m", in the level's colour when something's wrong.
struct StatusLine: View {
    var row: RowInfo
    var state: RigState?
    var now: Double
    var text: String {
        // As the web page: a problem counts from when it began, guiding from when guiding started
        let running = state?.state == "guiding" || (state?.isTracker == true && state?.armed == true)
        let since: Double? = row.look == "fault" ? nil
            : ["warn", "alert"].contains(row.look) ? state?.since
            : running ? state?.guiding_since : nil
        return row.text + (since.map { " · " + elapsed(now - $0) } ?? "")
    }
    var body: some View {
        let bad = ["warn", "alert", "fault"].contains(row.look)
        Text(text)
            .font(.subheadline.weight(bad ? .semibold : .regular))
            .foregroundStyle(bad ? Theme.figure(row.look == "fault" ? "alert" : row.look) : Theme.text2)
            .lineLimit(1)
    }
}

/// A filter name with the filters icon in front.
struct FilterLabel: View {
    var text: String
    var body: some View {
        HStack(spacing: 4) {
            Image(systemName: "camera.aperture").imageScale(.small)
            Text(text)
        }
    }
}

/// The widest filter label on the screen.
struct LabelWidthKey: PreferenceKey {
    static var defaultValue: CGFloat = 0
    static func reduce(value: inout CGFloat, nextValue: () -> CGFloat) { value = max(value, nextValue()) }
}

/// How far through its planned frames the target is, with the count inside the bar.
struct PlanBar: View {
    var fraction: Double
    var label: String
    var width: CGFloat? = 110       // nil: as wide as there's room for
    var height: CGFloat = 18
    var body: some View {
        GeometryReader { g in
            ZStack(alignment: .leading) {
                Capsule().fill(Theme.line)
                Capsule().fill(Theme.grey).frame(width: max(18, g.size.width * fraction))
                Text(label).font(.caption.weight(.semibold).monospacedDigit()).foregroundStyle(Theme.text)
                    .lineLimit(1).frame(maxWidth: .infinity)
            }
        }
        .frame(width: width, height: height)
        .frame(maxWidth: width == nil ? .infinity : nil)
        .accessibilityLabel("\(label) frames")
    }
}

struct Fact: View {
    var label: String
    var value: String?
    var color: Color
    var body: some View {
        (Text(label + " ").foregroundStyle(Theme.muted) + Text(value ?? "–").foregroundStyle(color))
            .font(.subheadline.monospacedDigit())
            .lineLimit(1)
            .fixedSize()
    }
}

struct TrackerFacts: View {
    var s: RigState
    var body: some View {
        let t = s.tracker
        let stars = Fact(label: "Stars", value: t?.stars.map(String.init), color: Theme.text)
        let size = Fact(label: "Size", value: t?.star_size.map { String(format: "%.1f″", $0) }, color: Theme.text)
        ViewThatFits(in: .horizontal) {     // in a narrow row Left goes first, so the frame count isn't cut short
            HStack(spacing: 14) {
                stars; size
                if let r = t?.remaining_s { Fact(label: "Left", value: elapsed(r), color: Theme.text) }
            }
            HStack(spacing: 10) { stars; size }
            stars
        }
    }
}

struct BigFigure: View {
    var figure: String?
    var look: String
    var size: CGFloat
    var body: some View {
        HStack(alignment: .firstTextBaseline, spacing: 2) {
            Text(figure ?? "--")
                .font(.system(size: size, weight: .semibold, design: .rounded).monospacedDigit())
                .foregroundStyle(figure == nil ? Theme.grey : Theme.figure(look))
                .minimumScaleFactor(0.6)
                .lineLimit(1)
                .fixedSize(horizontal: figure?.contains("/") ?? false, vertical: false)   // "12/40" is never cut to "12/…"
            if let f = figure, !f.contains("/") {
                Text("″").font(.system(size: size * 0.4, weight: .semibold)).foregroundStyle(Theme.muted)
                    .baselineOffset(size * 0.38)        // up to the top of the digits, like a unit mark
            }
        }
    }
}

/// The last 10 minutes of the alert figure, with the warn and alert lines dashed.
struct Sparkline: View {
    var trend: Trend
    var warn: Double?
    var alert: Double?
    var body: some View {
        let pts = trend.total.enumerated().compactMap { i, v in v.map { (i, $0) } }
        let top = max(alert ?? 1, pts.map(\.1).max() ?? 0) * 1.15
        Chart {
            if !pts.isEmpty, let warn {
                RuleMark(y: .value("warn", warn)).foregroundStyle(Theme.amber.opacity(0.7))
                    .lineStyle(StrokeStyle(lineWidth: 1, dash: [3, 3]))
            }
            if !pts.isEmpty, let alert {
                RuleMark(y: .value("alert", alert)).foregroundStyle(Theme.red.opacity(0.7))
                    .lineStyle(StrokeStyle(lineWidth: 1, dash: [3, 3]))
            }
            ForEach(Array(trend.total.enumerated()), id: \.offset) { i, v in
                if let v {
                    LineMark(x: .value("t", i), y: .value("rms", v), series: .value("s", "rms"))
                        .foregroundStyle(Theme.text2)
                        .lineStyle(StrokeStyle(lineWidth: 1.5))
                        .interpolationMethod(.monotone)
                }
            }
        }
        .chartXScale(domain: 0...max(1, trend.total.count - 1))
        .chartYScale(domain: 0...top)
        .chartXAxis(.hidden)
        .chartYAxis(.hidden)
        .accessibilityHidden(true)
    }
}

struct DemoBanner: View {
    var openSettings: () -> Void
    var body: some View {
        HStack {
            Image(systemName: "sparkles")
            Text("Demo: made-up rigs").font(.subheadline.weight(.semibold))
            Spacer()
            Button("Settings", action: openSettings).font(.subheadline)
        }
        .foregroundStyle(Theme.text2)
        .padding(12)
        .background(Theme.row, in: RoundedRectangle(cornerRadius: 14))
    }
}

struct ProblemView: View {
    var text: String
    var openSettings: () -> Void
    var body: some View {
        VStack(spacing: 12) {
            Image(systemName: "wifi.exclamationmark").font(.largeTitle).foregroundStyle(Theme.muted)
            Text(text).foregroundStyle(Theme.text)
            Text("The app reaches the monitor on your home network (or over Tailscale). Live Activity and alerts still arrive while you're away.")
                .font(.footnote).foregroundStyle(Theme.muted).multilineTextAlignment(.center)
            Button("Check the address", action: openSettings).buttonStyle(MainButton())
        }
        .padding(.top, 60)
        .padding(.horizontal, 20)
    }
}

struct Footer: View {
    var version: String?
    var body: some View {
        VStack(spacing: 2) {
            if let version { Text("Astro Rig Monitor \(version)") }
            Text("Nothing here changes a rig. Arm and Disarm only switch alerts.")
        }
        .font(.footnote).foregroundStyle(Theme.muted).multilineTextAlignment(.center)
        .padding(.top, 12)
    }
}

/// The tools' main button: filled with the accent, 12 pt corners.
struct MainButton: ButtonStyle {
    func makeBody(configuration c: Configuration) -> some View {
        c.label.font(.system(size: 17, weight: .semibold)).foregroundStyle(Theme.onAccent)
            .padding(.horizontal, 20).frame(minHeight: 50)
            .background(Theme.accent.opacity(c.isPressed ? 0.8 : 1), in: RoundedRectangle(cornerRadius: 12))
    }
}
