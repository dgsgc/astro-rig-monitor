// The picture widgets for the Home Screen: the last sub beside the all-sky camera (medium), one of them (small), or
// both above the rigs with their targets and frames (large). Each picture has its own time, and loses its colour on
// its own once it's old.

import SwiftUI
import WidgetKit

struct PicturesWidget: Widget {
    var body: some WidgetConfiguration {
        AppIntentConfiguration(kind: "Pictures", intent: PictureOptions.self, provider: PicturesProvider()) { e in
            PicturesView(entry: e)
                .containerBackground(for: .widget) { WidgetLook.background }
                .widgetURL(URL(string: "astrorigmonitor://open"))
        }
        .configurationDisplayName("Last Sub and Sky")
        .description("The last sub and the all-sky camera. The large size adds your rigs.")
        .supportedFamilies([.systemSmall, .systemMedium, .systemLarge])
        .contentMarginsDisabled()
    }
}

/// One half of the widget: a picture and when it was taken, or why there isn't one.
struct Pane {
    var title: String
    let image: CGImage?
    let grey: CGImage?     // for when it's old: widgets ignore SwiftUI's saturation
    var picture: WidgetPicture?
    var none = ("", "")

    init(title: String, image: CGImage? = nil, picture: WidgetPicture? = nil, none: (String, String) = ("", "")) {
        self.title = title; self.image = image; self.picture = picture; self.none = none
        grey = image.flatMap(PictureStore.grey)
    }
}

struct PicturesEntry: TimelineEntry {
    var date: Date
    var answer: News.Answer
    var panes: [Pane] = []
}

struct PicturesProvider: AppIntentTimelineProvider {
    func placeholder(in context: Context) -> PicturesEntry { sample(context.family, .init()) }

    func snapshot(for o: PictureOptions, in context: Context) async -> PicturesEntry {
        context.isPreview ? sample(context.family, o) : await entry(o, context.family)
    }

    func timeline(for o: PictureOptions, in context: Context) async -> Timeline<PicturesEntry> {
        let e = await entry(o, context.family)
        var marks = e.panes.compactMap(\.picture?.at)
        if case .news(let n) = e.answer { marks.append(n.at) }
        return Timeline(entries: Ageing.dates(marks).map { PicturesEntry(date: $0, answer: e.answer, panes: e.panes) }, policy: .after(.now + 15 * 60))
    }

    private func sample(_ f: WidgetFamily, _ o: PictureOptions) -> PicturesEntry {
        let n = News.sample()
        var panes = [demo("Last sub", n.subs[0]), demo("All-sky", n.skies[0])]
        if f == .systemSmall { panes = [panes[o.small == .sky ? 1 : 0]] }
        return PicturesEntry(date: .now, answer: .news(n), panes: panes)
    }
    private func demo(_ title: String, _ p: WidgetPicture) -> Pane {
        let d = Bundle.main.url(forResource: p.path, withExtension: "jpg").flatMap { try? Data(contentsOf: $0) }
        return Pane(title: title, image: d.flatMap { PictureStore.image($0, side: 600) }, picture: p)
    }

    private func entry(_ o: PictureOptions, _ f: WidgetFamily) async -> PicturesEntry {
        if AppShare.demo { return sample(f, o) }
        let a = await News.fetch()
        guard case .news(let n) = a else { return PicturesEntry(date: .now, answer: a) }
        let sub = n.sub(for: o.rigID), sky = n.sky(for: o.cameraID, with: sub)
        // Without a camera the sub has the whole widget, and with only trackers (no subs) the sky does.
        let wantSub = f == .systemSmall ? o.small == .sub : !(n.onlyTrackers && sky != nil)
        let wantSky = f == .systemSmall ? o.small == .sky : (sky != nil || o.cameraID != nil)
        let side = wantSub && wantSky || f == .systemSmall ? 600 : PictureStore.longSide
        var panes: [Pane] = []
        if wantSub { panes.append(await pane("Last sub", sub, n, side, none: ("No sub yet", "It shows here when one arrives"))) }
        if wantSky { panes.append(await pane("All-sky", sky, n, side, none: ("No all-sky camera", "Add one in the monitor"))) }
        return PicturesEntry(date: .now, answer: a, panes: panes)
    }

    private func pane(_ title: String, _ p: WidgetPicture?, _ n: News, _ side: Int, none: (String, String)) async -> Pane {
        guard let p else { return Pane(title: title, none: none) }
        let got = await PictureStore.get(p, fetch: n.reached)
        return Pane(title: title, image: got.data.flatMap { PictureStore.image($0, side: side) }, picture: got.picture)
    }
}

struct PicturesView: View {
    var entry: PicturesEntry
    @Environment(\.widgetFamily) private var family
    @Environment(\.widgetRenderingMode) private var mode

    var body: some View {
        if case .news(let n) = entry.answer {
            if family == .systemLarge {
                GeometryReader { g in
                    VStack(spacing: 0) {
                        panes(n).frame(height: g.size.height * 0.41)
                        RigLines(n: n, now: entry.date)
                    }
                }
            } else {
                panes(n)
            }
        } else {
            WidgetMessage(head: family == .systemSmall && entry.panes.isEmpty ? "Pictures" : "Last sub and sky", answer: entry.answer)
        }
    }

    private func panes(_ n: News) -> some View {
        HStack(spacing: 2) {
            ForEach(Array(entry.panes.enumerated()), id: \.offset) { i, p in
                PaneView(pane: p, n: n, now: entry.date, mark: i == 0)
            }
        }
        .background(mode == .fullColor && entry.panes.allSatisfy { $0.picture != nil } ? Color.black : .clear)
    }
}

struct PaneView: View {
    var pane: Pane
    var n: News
    var now: Date
    var mark: Bool
    @Environment(\.widgetFamily) private var family
    @Environment(\.widgetRenderingMode) private var mode

    var body: some View {
        if let p = pane.picture { shown(p) } else {
            VStack(alignment: .leading, spacing: 0) {
                WidgetHead(title: pane.title, mark: mark); Spacer(minLength: 4)
                WidgetNote(title: pane.none.0, text: pane.none.1)
            }
            .padding(14)
            .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        }
    }

    private func shown(_ p: WidgetPicture) -> some View {
        let old = Ageing.isOld(p.at, now)
        let head = old ? Color(white: 0.84) : Color(red: 0x7f / 255, green: 0xd5 / 255, blue: 0x96 / 255)
        return VStack(alignment: .leading, spacing: 1) {
            HStack(spacing: 5) {
                if mark { AppMark(size: 16, color: head) }
                Text(pane.title).sized(14, .bold).foregroundStyle(head)
            }
            .widgetAccentable()
            Spacer(minLength: 0)
            Text(old ? Ageing.clock(p.at, now) : Ageing.time(p.at)).sized(20, .bold)
            Text(under(p, old: old)).sized(13).foregroundStyle(Color(white: 0.9))
        }
        .lineLimit(1).minimumScaleFactor(0.75)
        .foregroundStyle(.white)
        .padding(14)
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        .background { picture(old: old) }
        .clipped()
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("\(pane.title), \(p.name)")
        .accessibilityValue("Taken at \(Ageing.time(p.at)), \(old ? Ageing.old(p.at, now) : Ageing.ago(p.at, now))\(why(p, old: old).map { ". " + $0 } ?? "")")
    }

    private func why(_ p: WidgetPicture, old: Bool) -> String? {
        guard old else { return nil }
        if !n.reached { return "Can’t reach monitor" }
        return p.answering ? nil : family == .systemSmall ? "No new picture" : "Not answering"
    }
    private func under(_ p: WidgetPicture, old: Bool) -> String {
        if let w = why(p, old: old) { return w }
        return "\(p.name), " + (old ? Ageing.old(p.at, now) : Ageing.ago(p.at, now))
    }

    @ViewBuilder private func picture(old: Bool) -> some View {
        let image = (old ? pane.grey : pane.image).map {
            Image(decorative: $0, scale: 1).resizable().widgetAccentedRenderingMode(.desaturated).scaledToFill()
                .opacity(old ? 0.6 : 1)
        }
        if mode == .fullColor {
            ZStack {
                Color(red: 0x17 / 255, green: 0x1b / 255, blue: 0x21 / 255)
                image
                LinearGradient(stops: [.init(color: .black.opacity(0.62), location: 0), .init(color: .clear, location: 0.4),
                                       .init(color: .clear, location: 0.48), .init(color: .black.opacity(0.8), location: 1)], startPoint: .top, endPoint: .bottom)
            }
        } else {
            // On tinted and clear Home Screens iOS paints every solid colour white, a dark shade too. So the picture
            // itself fades out behind the words instead.
            image.mask {
                LinearGradient(stops: [.init(color: .black.opacity(0.35), location: 0), .init(color: .black, location: 0.4),
                                       .init(color: .black, location: 0.5), .init(color: .black.opacity(0.25), location: 0.9)], startPoint: .top, endPoint: .bottom)
            }
        }
    }
}

/// The large size's lower half: each rig's state in words, its target and frames.
struct RigLines: View {
    var n: News
    var now: Date
    @Environment(\.widgetRenderingMode) private var mode
    var body: some View {
        let old = Ageing.isOld(n.at, now)
        VStack(spacing: 0) {
            WidgetHead(title: n.rigs.rest(old: old).map { "Rigs, " + $0 } ?? "Rigs",
                       age: old ? Ageing.clock(n.at, now) : Ageing.ago(n.at, now), old: old, mark: false)
                .padding(.bottom, 3)
            ForEach(Array(n.rigs.firstFour.enumerated()), id: \.element.id) { i, r in
                if i > 0 { WidgetLook.line.frame(height: 1).opacity(mode == .fullColor ? 1 : 0.25) }
                VStack(spacing: 0) {
                    HStack(spacing: 6) {
                        RigMark(look: r.look, old: old).font(.system(size: 12)).frame(width: 13)
                        Text(r.name).sized(14, .semibold).foregroundStyle(old ? WidgetLook.quiet : WidgetLook.text)
                        Spacer(minLength: 6)
                        Text(r.text).sized(13, r.problem > 0 && !old ? .semibold : .regular)
                            .foregroundStyle(r.problem > 0 && !old ? WidgetLook.color(r.look) : WidgetLook.quiet)
                    }
                    if r.target != nil || r.frames != nil {
                        HStack { Text(r.target ?? ""); Spacer(minLength: 6); Text(r.frames ?? "").layoutPriority(1) }
                            .sized(13).foregroundStyle(WidgetLook.quiet)
                    }
                }
                .lineLimit(1).minimumScaleFactor(0.85)
                .frame(maxHeight: 48)
                .accessibilityElement(children: .ignore)
                .accessibilityLabel(r.name)
                .accessibilityValue([old ? "Not known now. Last news: \(r.spokenState)" : r.spokenState, r.target, r.frames].compactMap { $0 }.joined(separator: ", "))
            }
            Spacer(minLength: 0)
        }
        .padding(.horizontal, 14).padding(.top, 9).padding(.bottom, 12)
    }
}
