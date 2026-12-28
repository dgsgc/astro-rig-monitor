// The Rigs widget for the Home Screen: a mark and the name of up to four rigs, and how old the news is.

import SwiftUI
import WidgetKit

struct RigsWidget: Widget {
    var body: some WidgetConfiguration {
        StaticConfiguration(kind: "Rigs", provider: RigsProvider()) { e in
            RigsSmall(entry: e)
                .containerBackground(for: .widget) { WidgetLook.background }
                .widgetURL(URL(string: "astrorigmonitor://open"))
        }
        .configurationDisplayName("Rigs")
        .description("How each rig is doing, and when the monitor last said so.")
        .supportedFamilies([.systemSmall])
        .contentMarginsDisabled()
    }
}

/// The shared design's colours, for a dark and a light Home Screen.
enum WidgetLook {
    static func pick(_ dark: UInt32, _ light: UInt32) -> Color {
        Color(uiColor: UIColor { t in
            let v = t.userInterfaceStyle == .dark ? dark : light
            return UIColor(red: CGFloat((v >> 16) & 0xff) / 255, green: CGFloat((v >> 8) & 0xff) / 255, blue: CGFloat(v & 0xff) / 255, alpha: 1)
        })
    }
    static let background = pick(0x171b21, 0xffffff), text = pick(0xe6e9ee, 0x1b1f24), quiet = pick(0xa9b2bf, 0x4b5461)
    static let green = pick(0x4fb06d, 0x237a43), amber = pick(0xf0a530, 0x9a5b00), red = pick(0xff6b62, 0xb3261e), grey = pick(0x8a94a3, 0x69727f)
}

/// A rig's mark. Its shape says as much as its colour, for tinted Home Screens and anyone who can't tell the colours apart.
struct RigMark: View {
    var look: String
    var old = false
    var body: some View {
        Group {
            if old { Image(systemName: "minus").foregroundStyle(WidgetLook.grey) }
            else {
                switch look {
                case "ok": Image(systemName: "circle.fill").foregroundStyle(WidgetLook.green)
                case "warn": Image(systemName: "exclamationmark.circle").foregroundStyle(WidgetLook.amber)
                case "alert": Image(systemName: "exclamationmark.circle.fill").foregroundStyle(WidgetLook.red)
                default: Image(systemName: "circle").foregroundStyle(WidgetLook.grey)
                }
            }
        }
        .fontWeight(.semibold)
        .widgetAccentable()
        .accessibilityHidden(true)
    }
}

/// The tool's icon and the widget's title, and the age of what it shows.
struct WidgetHead: View {
    var title: String
    var age: String?
    var old = false
    var body: some View {
        HStack(spacing: 5) {
            AppMark(size: 16, color: old ? WidgetLook.grey : WidgetLook.green).widgetAccentable().accessibilityHidden(true)
            Text(title).font(.system(size: 14, weight: .bold)).foregroundStyle(old ? WidgetLook.grey : WidgetLook.green).widgetAccentable()
            Spacer(minLength: 4)
            if let age {
                Text(age).font(.system(size: old ? 14 : 13, weight: old ? .bold : .regular)).foregroundStyle(old ? WidgetLook.text : WidgetLook.quiet)
            }
        }
        .lineLimit(1).minimumScaleFactor(0.85)
    }
}

struct WidgetNote: View {
    var title, text: String
    var body: some View {
        VStack(alignment: .leading, spacing: 3) {
            Text(title).font(.system(size: 14, weight: .semibold)).foregroundStyle(WidgetLook.text)
            Text(text).font(.system(size: 13)).foregroundStyle(WidgetLook.quiet)
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }
}

struct RigsSmall: View {
    var entry: RigsEntry

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            switch entry.news {
            case .noMonitor:
                WidgetHead(title: "Rigs"); Spacer()
                WidgetNote(title: "Open the app", text: "To choose your monitor")
            case .none:
                WidgetHead(title: "Rigs", old: true); Spacer()
                WidgetNote(title: "Can’t reach the monitor", text: "Nothing to show yet")
            case .rigs(let rigs, let at, let reached):
                list(rigs, at: at, reached: reached)
            }
        }
        .padding(.horizontal, 12).padding(.vertical, 13)
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
    }

    @ViewBuilder private func list(_ all: [WidgetRig], at: Date, reached: Bool) -> some View {
        let old = entry.date.timeIntervalSince(at) >= News.oldAfter - 1
        let rigs = Self.first4(all)
        let more = all.count - rigs.count
        let foot = foot(all, more: more, at: at, old: old, reached: reached)
        WidgetHead(title: "Rigs", age: old ? "At " + at.formatted(date: .omitted, time: .shortened) : Ageing.ago(at, entry.date), old: old)
        Spacer(minLength: 2)
        VStack(alignment: .leading, spacing: 4) {
            ForEach(rigs) { r in
                HStack(spacing: 7) {
                    RigMark(look: r.look, old: old).font(.system(size: 14)).frame(width: 16)
                    Text(r.name).font(.system(size: 15, weight: old ? .medium : .semibold)).foregroundStyle(old ? WidgetLook.quiet : WidgetLook.text).lineLimit(1)
                }
                .frame(height: 20)
                .accessibilityElement(children: .ignore)
                .accessibilityLabel(old ? "\(r.name): not known now. Was \(r.spoken.dropFirst(r.name.count + 2))" : r.spoken)
            }
        }
        Spacer(minLength: 2)
        if let foot { Text(foot).font(.system(size: 13)).foregroundStyle(WidgetLook.quiet).lineLimit(1).minimumScaleFactor(0.85) }
    }

    private func foot(_ all: [WidgetRig], more: Int, at: Date, old: Bool, reached: Bool) -> String? {
        if old {
            if !reached { return "Can’t reach monitor" }
            let n = all.filter { $0.look == "alert" }.count
            return n > 0 ? "\(n) \(n == 1 ? "was" : "were") in ALERT" : "Old: " + Ageing.old(at, entry.date)
        }
        guard more > 0 else { return nil }
        let hidden = all.filter { $0.problem > 0 }.count - Self.first4(all).filter { $0.problem > 0 }.count
        return hidden > 0 ? "+\(more) more, \(hidden) not OK" : "+\(more) more, no alerts"
    }

    /// Up to four keep their own order; with more, the ones with problems come first.
    static func first4(_ rigs: [WidgetRig]) -> [WidgetRig] {
        guard rigs.count > 4 else { return rigs }
        return Array(rigs.enumerated().sorted { ($1.element.problem, $0.offset) < ($0.element.problem, $1.offset) }.map(\.element).prefix(4))
    }
}
