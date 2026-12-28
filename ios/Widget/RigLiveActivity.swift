// The Live Activity: Lock Screen rows, and the Dynamic Island (a dot per rig when compact).

import ActivityKit
import SwiftUI
import WidgetKit

@main
struct RigWidgets: WidgetBundle {
    var body: some Widget {
        RigLiveActivity()
        RigsWidget()
        PicturesWidget()
    }
}

struct RigLiveActivity: Widget {
    var body: some WidgetConfiguration {
        ActivityConfiguration(for: RigActivityAttributes.self) { context in
            FamilyView(state: context.state, stale: context.isStale)
                .activityBackgroundTint(Color.black.opacity(0.55))
                .activitySystemActionForegroundColor(.white)
                .widgetURL(URL(string: "astrorigmonitor://open"))
        } dynamicIsland: { context in
            let st = context.state
            return DynamicIsland {
                DynamicIslandExpandedRegion(.leading) {
                    Label("Rigs", systemImage: "scope").font(.caption).foregroundStyle(.secondary)
                }
                DynamicIslandExpandedRegion(.trailing) {
                    Text(Date(timeIntervalSince1970: st.ts), style: .time)
                        .font(.caption).foregroundStyle(.secondary)
                }
                DynamicIslandExpandedRegion(.bottom) {
                    RigRows(rigs: st.rigs, stale: context.isStale, compact: true)
                }
            } compactLeading: {
                Image(systemName: "scope").foregroundStyle(context.isStale ? .gray : Look.color(st.worst))
            } compactTrailing: {
                CompactTrailing(rigs: st.rigs, stale: context.isStale)
            } minimal: {
                LookDot(look: context.isStale ? "idle" : st.worst, size: 12)
            }
            .widgetURL(URL(string: "astrorigmonitor://open"))
            .keylineTint(Look.color(st.worst))
        }
        .supplementalActivityFamilies([.small])     // its own layout on the Apple Watch Smart Stack
    }
}

/// The Lock Screen layout on the iPhone; a compact one on the Apple Watch (activity family .small).
struct FamilyView: View {
    @Environment(\.activityFamily) private var family
    var state: RigActivityAttributes.ContentState
    var stale: Bool
    var body: some View {
        if family == .small {
            WatchView(state: state, stale: stale)
        } else {
            LockScreenView(state: state, stale: stale)
        }
    }
}

/// Apple Watch: the app's badge down the left (the Smart Stack names no app), then a short row per rig
/// (dot, name, figure), the worst rig first when space runs out.
struct WatchView: View {
    var state: RigActivityAttributes.ContentState
    var stale: Bool
    var body: some View {
        HStack(alignment: .center, spacing: 8) {
            AppBadge(size: 28)
            rows
        }
        .foregroundStyle(.white)
        .padding(.horizontal, 2)
    }

    private var rows: some View {
        VStack(alignment: .leading, spacing: 2) {
            if state.rigs.isEmpty {
                Label("No rigs armed", systemImage: "scope").font(.caption2).foregroundStyle(.secondary)
            }
            ForEach(state.rigs) { r in
                HStack(spacing: 5) {
                    LookDot(look: stale ? "idle" : r.look, size: 8)
                    Text(r.name).font(.caption2.weight(.semibold)).lineLimit(1)
                    Spacer(minLength: 2)
                    Text(stale ? "–" : (r.figureText ?? r.text))
                        .font(.caption2.monospacedDigit().weight(.semibold)).lineLimit(1)
                        .foregroundStyle(stale ? .gray : r.color)
                }
            }
            if stale {
                Text("Not updating").font(.system(size: 10)).foregroundStyle(.orange)
            }
        }
    }
}

/// Compact Dynamic Island: one rig shows its figure; several show a dot each.
struct CompactTrailing: View {
    var rigs: [RigActivityAttributes.Rig]
    var stale: Bool
    var body: some View {
        if rigs.count == 1, let f = rigs[0].figureText, !stale {
            Text(f).font(.caption.monospacedDigit().weight(.semibold)).foregroundStyle(rigs[0].color)
        } else {
            HStack(spacing: 3) {
                ForEach(rigs) { r in LookDot(look: stale ? "idle" : r.look, size: 8) }
            }
        }
    }
}

struct LockScreenView: View {
    var state: RigActivityAttributes.ContentState
    var stale: Bool
    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack {
                Image(systemName: "scope")
                Text("Astro Rig Monitor").font(.caption.weight(.semibold))
                Spacer()
                if stale {
                    Text("No update since \(Date(timeIntervalSince1970: state.ts).formatted(date: .omitted, time: .shortened))")
                        .font(.caption2).foregroundStyle(.orange)
                } else {
                    Text(Date(timeIntervalSince1970: state.ts), style: .time).font(.caption2)
                        .foregroundStyle(.secondary)
                }
            }
            .foregroundStyle(.white.opacity(0.8))
            RigRows(rigs: state.rigs, stale: stale, compact: false)
        }
        .padding(14)
    }
}

/// One line per rig in fixed columns, so short and long names line up: dot, name (all the room left),
/// a small 10-minute graph and the figure while guiding, or what the rig is doing instead. The colour says how the rig is doing; the words (why) are in
/// the alert banner and the app. The Lock Screen gives an activity about 160 points, so one line
/// each keeps four rigs well inside it.
struct RigRows: View {
    var rigs: [RigActivityAttributes.Rig]
    var stale: Bool
    var compact: Bool
    var body: some View {
        if rigs.isEmpty {
            Text("No rigs armed").font(.subheadline).foregroundStyle(.secondary)
        }
        VStack(alignment: .leading, spacing: compact ? 3 : 5) {
            ForEach(rigs) { r in
                HStack(spacing: 8) {
                    LookDot(look: stale ? "idle" : r.look)
                    Text(r.name).font(.subheadline.weight(.semibold)).lineLimit(1).truncationMode(.tail)
                        .frame(maxWidth: .infinity, alignment: .leading)
                    if let f = r.figureText, !stale {
                        Sparkline(points: r.trend, lim: r.lim, color: r.color)
                            .frame(width: compact ? 54 : 70, height: 16)
                        Text(f).font(.subheadline.monospacedDigit().weight(.semibold))
                            .foregroundStyle(r.color)
                            .lineLimit(1).frame(width: 54, alignment: .trailing)
                    } else {
                        // not guiding normally (idle, paused, star lost, closed for the weather): say so
                        Text(stale ? "–" : r.text).font(.subheadline.weight(.semibold))
                            .foregroundStyle(stale ? .gray : (r.look == "ok" || r.look == "idle" ? .secondary : r.color))
                            .lineLimit(1).minimumScaleFactor(0.8)
                            .frame(width: compact ? 116 : 132, alignment: .trailing)
                    }
                }
                .accessibilityElement(children: .combine)
                .accessibilityLabel("\(r.name), \(r.text)\(r.figureText.map { ", " + $0 } ?? "")")
            }
        }
        .foregroundStyle(.white)
    }
}

/// The rig's total RMS over the last 10 minutes, from 0 up to its alert level (or higher, if it went
/// higher), so a line near the top means trouble. Gaps (no guiding) break the line.
struct Sparkline: View {
    var points: [Double?]?
    var lim: Double?
    var color: Color
    var body: some View {
        Canvas { ctx, size in
            guard let pts = points, pts.count > 1 else { return }
            let top = max(lim ?? 1.5, pts.compactMap { $0 }.max() ?? 0) * 1.05
            guard top > 0 else { return }
            let dx = size.width / CGFloat(pts.count - 1)
            var path = Path()
            var drawing = false
            for (i, v) in pts.enumerated() {
                guard let v else { drawing = false; continue }
                let p = CGPoint(x: CGFloat(i) * dx, y: size.height * (1 - CGFloat(min(v, top) / top)))
                if drawing { path.addLine(to: p) } else { path.move(to: p); drawing = true }
            }
            ctx.stroke(path, with: .color(color), style: StrokeStyle(lineWidth: 1.5, lineCap: .round, lineJoin: .round))
        }
        .accessibilityHidden(true)
    }
}

#if DEBUG
#Preview("Lock Screen", as: .content, using: RigActivityAttributes(title: "Astro Rig Monitor")) {
    RigLiveActivity()
} contentStates: {
    RigActivityAttributes.ContentState.sample
}
#endif
