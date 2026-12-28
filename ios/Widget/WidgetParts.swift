// What the Home Screen widgets share: when they change by themselves, colours, marks and headings.
//
// iOS decides when a widget may fetch again. So each fetch also plans how the widget looks as its news ages: after
// 30 minutes (News.oldAfter) it loses its colour by itself, with no need to reach the monitor.

import SwiftUI
import WidgetKit

enum Ageing {
    /// When to redraw: often while it's fresh, then less and less for two days, and exactly when something turns old.
    static func dates(_ marks: [Date], now: Date = .now) -> [Date] {
        let steps: [Double] = [5, 10, 15, 20, 25, 30, 45, 60, 90, 120, 180, 240, 360, 480, 720, 1080, 1440, 2880]
        let turns = marks.map { $0 + News.oldAfter }.filter { $0 > now }
        return ([now] + steps.map { now + $0 * 60 } + turns).sorted()
            .reduce(into: []) { a, d in if d.timeIntervalSince(a.last ?? .distantPast) >= 1 { a.append(d) } }
    }
    static func isOld(_ at: Date, _ now: Date) -> Bool { now.timeIntervalSince(at) >= News.oldAfter - 1 }
    private static func minutes(_ at: Date, _ now: Date) -> Int { max(0, Int((now.timeIntervalSince(at) + 1) / 60)) }

    static func ago(_ at: Date, _ now: Date) -> String {
        let m = minutes(at, now)
        return m < 1 ? "just now" : "\(m) min ago"
    }
    /// Rounded down: between redraws it may be a little older than it says, never newer.
    static func old(_ at: Date, _ now: Date) -> String {
        let m = minutes(at, now)
        if m < 60 { return "\(m) min old" }
        if m < 180 { return m % 60 == 0 ? "\(m / 60) h old" : "\(m / 60) h \(m % 60) min old" }
        return m < 48 * 60 ? "\(m / 60) h old" : "\(m / 1440) days old"
    }
    /// "At 21:10", or the day once that's no longer enough.
    static func clock(_ at: Date, _ now: Date) -> String {
        now.timeIntervalSince(at) < 20 * 3600 ? "At " + time(at) : at.formatted(.dateTime.day().month(.abbreviated))
    }
    static func time(_ at: Date) -> String { at.formatted(date: .omitted, time: .shortened) }
}

/// The shared design's colours, for a dark and a light Home Screen.
enum WidgetLook {
    static func pick(_ dark: UInt32, _ light: UInt32) -> Color {
        Color(uiColor: UIColor { t in
            let v = t.userInterfaceStyle == .dark ? dark : light
            return UIColor(red: CGFloat((v >> 16) & 0xff) / 255, green: CGFloat((v >> 8) & 0xff) / 255, blue: CGFloat(v & 0xff) / 255, alpha: 1)
        })
    }
    static let background = pick(0x171b21, 0xffffff), text = pick(0xe6e9ee, 0x1b1f24), quiet = pick(0xa9b2bf, 0x4b5461), line = pick(0x2a3038, 0xe3e7ec)
    static let green = pick(0x4fb06d, 0x237a43), amber = pick(0xf0a530, 0x9a5b00), red = pick(0xff6b62, 0xb3261e), grey = pick(0x8a94a3, 0x69727f)

    static func color(_ look: String) -> Color { look == "ok" ? green : look == "warn" ? amber : look == "alert" ? red : grey }
}

/// Text grows a little with the reader's text size, as far as a widget has room for.
struct Sized: ViewModifier {
    var size: CGFloat, weight: Font.Weight
    @ScaledMetric(relativeTo: .body) private var unit = 1.0
    func body(content: Content) -> some View { content.font(.system(size: size * min(1.12, max(1, unit)), weight: weight)) }
}
extension View { func sized(_ s: CGFloat, _ w: Font.Weight = .regular) -> some View { modifier(Sized(size: s, weight: w)) } }

/// A rig's mark. Its shape says as much as its colour, for tinted Home Screens and anyone who can't tell the colours apart.
struct RigMark: View {
    var look: String
    var old = false
    private var symbol: String {
        if old { return "minus" }
        switch look {
        case "ok": return "circle.fill"
        case "warn": return "exclamationmark.circle"
        case "alert": return "exclamationmark.circle.fill"
        default: return "circle"
        }
    }
    var body: some View {
        Image(systemName: symbol).foregroundStyle(old ? WidgetLook.grey : WidgetLook.color(look)).fontWeight(.semibold)
            .widgetAccentable()
            .accessibilityHidden(true)
    }
}

/// The tool's icon and the widget's title, and the age of what it shows.
struct WidgetHead: View {
    var title: String
    var age: String?
    var old = false
    var mark = true
    var body: some View {
        // Small widgets on small screens: slightly smaller text first, and only then no title, so the time is never cut.
        ViewThatFits(in: .horizontal) {
            line(1)
            line(0.88)
            line(0.88, titled: !mark)
        }
        .lineLimit(1)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel(title)
        .accessibilityValue(age ?? "")
    }

    private func line(_ k: CGFloat, titled: Bool = true) -> some View {
        HStack(spacing: 0) {
            Group {
                if mark { AppMark(size: 16 * k, color: old ? WidgetLook.grey : WidgetLook.green).padding(.trailing, 5 * k) }
                if titled { Text(title).sized(14 * k, .bold).foregroundStyle(old ? WidgetLook.grey : WidgetLook.green) }
            }
            .widgetAccentable()
            Spacer(minLength: 5)
            if let age {
                Text(age.prefix(1).uppercased() + age.dropFirst()).sized((old ? 14 : 13) * k, old ? .bold : .regular)
                    .foregroundStyle(old ? WidgetLook.text : WidgetLook.quiet).layoutPriority(1)
            }
        }
        .minimumScaleFactor(0.8)
    }
}

struct WidgetNote: View {
    var title, text: String
    var body: some View {
        VStack(alignment: .leading, spacing: 3) {
            Text(title).sized(14, .semibold).foregroundStyle(WidgetLook.text)
            Text(text).sized(13).foregroundStyle(WidgetLook.quiet)
        }
        .minimumScaleFactor(0.85)
        .frame(maxWidth: .infinity, alignment: .leading)
        .accessibilityElement(children: .combine)
    }
}

/// A whole widget that has only something to say.
struct WidgetMessage: View {
    var head: String
    var answer: News.Answer
    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            if case .noMonitor = answer {
                WidgetHead(title: head); Spacer(minLength: 4)
                WidgetNote(title: "Open the app", text: "To choose your monitor")
            } else {
                WidgetHead(title: head, old: true); Spacer(minLength: 4)
                WidgetNote(title: "Can’t reach the monitor", text: "Nothing to show yet")
            }
        }
        .padding(14)
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
    }
}

extension [WidgetRig] {
    /// Up to four keep their own order; with more, the ones with problems come first.
    var firstFour: [WidgetRig] {
        guard count > 4 else { return self }
        return Array(enumerated().sorted { ($1.element.problem, $0.offset) < ($0.element.problem, $1.offset) }.map(\.element).prefix(4))
    }
    /// What's left out: "+2 more, no alerts".
    func rest(old: Bool) -> String? {
        guard count > 4 else { return nil }
        if old { return "+\(count - 4) more" }
        let hidden = filter { $0.problem > 0 }.count - firstFour.filter { $0.problem > 0 }.count
        return "+\(count - 4) more, " + (hidden > 0 ? "\(hidden) not OK" : "no alerts")
    }
}
