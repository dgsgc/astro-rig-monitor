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
        .description("How each rig is doing, and how old the news is.")
        .supportedFamilies([.systemSmall])
        .contentMarginsDisabled()
    }
}

struct RigsEntry: TimelineEntry {
    var date: Date
    var answer: News.Answer
}

struct RigsProvider: TimelineProvider {
    func placeholder(in context: Context) -> RigsEntry { RigsEntry(date: .now, answer: .news(.sample())) }

    func getSnapshot(in context: Context, completion: @escaping (RigsEntry) -> Void) {
        if context.isPreview { return completion(placeholder(in: context)) }
        Task { completion(RigsEntry(date: .now, answer: await News.fetch())) }
    }

    func getTimeline(in context: Context, completion: @escaping (Timeline<RigsEntry>) -> Void) {
        Task {
            let a = await News.fetch()
            var marks: [Date] = []
            if case .news(let n) = a { marks = [n.at] }
            completion(Timeline(entries: Ageing.dates(marks).map { RigsEntry(date: $0, answer: a) }, policy: .after(.now + 15 * 60)))
        }
    }
}

struct RigsSmall: View {
    var entry: RigsEntry

    var body: some View {
        if case .news(let n) = entry.answer { list(n) } else { WidgetMessage(head: "Rigs", answer: entry.answer) }
    }

    private func list(_ n: News) -> some View {
        let old = Ageing.isOld(n.at, entry.date)
        let foot = foot(n, old: old)
        return VStack(alignment: .leading, spacing: 0) {
            WidgetHead(title: "Rigs", age: old ? Ageing.clock(n.at, entry.date) : Ageing.ago(n.at, entry.date), old: old)
            Spacer(minLength: 0).frame(maxHeight: 12)
            VStack(alignment: .leading, spacing: 0) {
                ForEach(n.rigs.firstFour) { r in
                    HStack(spacing: 7) {
                        RigMark(look: r.look, old: old).font(.system(size: 14)).frame(width: 16)
                        Text(r.name).sized(15, old ? .medium : .semibold).foregroundStyle(old ? WidgetLook.quiet : WidgetLook.text).lineLimit(1).minimumScaleFactor(0.85)
                    }
                    .frame(minHeight: 18, maxHeight: 24)
                    .accessibilityElement(children: .ignore)
                    .accessibilityLabel(r.name)
                    .accessibilityValue(old ? "Not known now. Last news: \(r.spokenState)" : r.spokenState)
                }
            }
            Spacer(minLength: 0)
            if let foot { Text(foot).sized(13).foregroundStyle(WidgetLook.quiet).lineLimit(1).minimumScaleFactor(0.8) }
        }
        .padding(.horizontal, 12).padding(.vertical, 13)
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
    }

    private func foot(_ n: News, old: Bool) -> String? {
        guard old else { return n.rigs.isEmpty ? "No rigs yet" : n.rigs.rest(old: false) }
        if !n.reached { return "Can’t reach monitor" }
        let k = n.rigs.filter { $0.look == "alert" }.count
        return k > 0 ? "\(k) \(k == 1 ? "was" : "were") in ALERT" : Ageing.old(n.at, entry.date).prefix(1).uppercased() + Ageing.old(n.at, entry.date).dropFirst()
    }
}
