// The Live Activity: Lock Screen rows, and the Dynamic Island (a dot per rig when compact).

import ActivityKit
import SwiftUI
import WidgetKit

@main
struct RigWidgets: WidgetBundle {
    var body: some Widget { RigLiveActivity() }
}

struct RigLiveActivity: Widget {
    var body: some WidgetConfiguration {
        ActivityConfiguration(for: RigActivityAttributes.self) { context in
            LockScreenView(state: context.state, stale: context.isStale)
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
                    Text(r.name).font(.subheadline.weight(.semibold)).lineLimit(1)
                    Text(r.text).font(.caption).foregroundStyle(.secondary).lineLimit(1)
                    Spacer(minLength: 4)
                    if let f = r.figureText {
                        Text(f).font(.subheadline.monospacedDigit().weight(.semibold))
                            .foregroundStyle(stale ? .gray : r.color)
                    }
                }
            }
        }
        .foregroundStyle(.white)
    }
}

#if DEBUG
#Preview("Lock Screen", as: .content, using: RigActivityAttributes(title: "Astro Rig Monitor")) {
    RigLiveActivity()
} contentStates: {
    RigActivityAttributes.ContentState.preview
}
#endif
