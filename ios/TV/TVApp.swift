// Astro Rig Monitor for Apple TV: the monitor's rigs on the big screen. Read-only, like the iPhone app:
// it reads the monitor's /events stream (MonitorFeed, shared with the iPhone app); the only thing it can
// change is whether the monitor alerts for a rig (Arm / Disarm), never the rig itself.
//
// Launch arguments for screenshots: -Demo YES -ScreenshotMode YES, -Tab rigs|sky|subs|settings, -Rig <id>.

import SwiftUI
import Charts
import CoreImage.CIFilterBuiltins

@main struct RigMonitorTV: App {
    @StateObject private var feed = MonitorFeed()
    var body: some Scene {
        WindowGroup {
            ZStack {
                Theme.bg.ignoresSafeArea()
                RootView()
            }
            .environmentObject(feed)
            .preferredColorScheme(.dark)
        }
    }
}

/// "192.168.1.10" → "http://192.168.1.10:8080/"; keeps a scheme and port given.
func monitorURL(_ typed: String) -> URL? {
    var s = typed.trimmingCharacters(in: .whitespacesAndNewlines)
    guard !s.isEmpty else { return nil }
    if !s.contains("://") { s = "http://" + s }
    guard var c = URLComponents(string: s), let host = c.host, !host.isEmpty else { return nil }
    if c.port == nil && c.scheme == "http" { c.port = 8080 }
    c.path = "/"
    c.query = nil
    return c.url
}

struct PicItem: Identifiable { let url: URL; var id: String { url.absoluteString } }

// MARK: - Root: choose a monitor first, then the tabs

struct RootView: View {
    @EnvironmentObject private var feed: MonitorFeed
    @AppStorage("Monitor") private var monitor = (Bundle.main.object(forInfoDictionaryKey: "ARMMonitorURL") as? String) ?? ""
    @AppStorage("Demo") private var demo = false
    @AppStorage("KeepAwake") private var keepAwake = true
    @AppStorage("AlertCover") private var alertCover = true
    @State private var tab = UserDefaults.standard.string(forKey: "Tab") ?? "rigs"
    @State private var path: [String] = UserDefaults.standard.string(forKey: "Rig").map { [$0] } ?? []
    @State private var coverRig: String?
    @State private var alerted: Set<String> = []

    var chosen: Bool { demo || monitorURL(monitor) != nil }

    var body: some View {
        Group {
            if chosen {
                TabView(selection: $tab) {
                    Tab("Rigs", systemImage: "square.grid.2x2", value: "rigs") {
                        NavigationStack(path: $path) {
                            Dashboard().navigationDestination(for: String.self) { RigPage(id: $0) { path = [] } }
                        }
                    }
                    Tab("All-Sky", systemImage: "sparkles", value: "sky") { SkyTab() }
                    Tab("Last Subs", systemImage: "photo.stack", value: "subs") { SubsTab() }
                    Tab("Settings", systemImage: "slider.horizontal.3", value: "settings") { SettingsTab() }
                }
            } else {
                ChooseMonitor()
            }
        }
        // The remote's Back (Menu) button on a rig's page goes back to all the rigs, wherever the focus is
        // (after "Open" from an alert it sits on the tab bar, and Back used to leave the app). On the list
        // itself it does what tvOS normally does.
        .onExitCommand(perform: chosen && tab == "rigs" && !path.isEmpty ? { path.removeLast() } : nil)
        .onAppear { connect(); UIApplication.shared.isIdleTimerDisabled = keepAwake }
        .onChange(of: monitor) { connect() }
        .onChange(of: demo) { connect() }
        .onChange(of: keepAwake) { UIApplication.shared.isIdleTimerDisabled = keepAwake }
        .onReceive(feed.$rigs) { checkAlerts($0) }
        .fullScreenCover(item: Binding(get: { coverRig.map { PicKey(id: $0) } }, set: { coverRig = $0?.id })) { key in
            AlertCover(id: key.id) {
                coverRig = nil
                tab = "rigs"
                path = [key.id]
            }
        }
    }

    struct PicKey: Identifiable { let id: String }

    private func connect() {
        if demo { feed.start(url: nil, demo: true) }
        else { feed.start(url: monitorURL(monitor), demo: false) }
        alerted = []
    }

    /// A rig newly in ALERT (and armed) takes the whole screen once, until it leaves ALERT.
    private func checkAlerts(_ rigs: [RigEntry]) {
        let now = feed.now
        let inAlert = Set(rigs.filter { r in
            r.state?.armed == true && RowInfo(r.state, beat: feed.heartbeat?.ts, now: now).look == "alert"
        }.map(\.id))
        let fresh = inAlert.subtracting(alerted)
        alerted = inAlert
        if alertCover, coverRig == nil, let first = rigs.first(where: { fresh.contains($0.id) }) {
            coverRig = first.id
        }
    }
}

// MARK: - Finding the monitor

struct ChooseMonitor: View {
    @StateObject private var finder = MonitorFinder()
    @AppStorage("Monitor") private var monitor = ""
    @AppStorage("Demo") private var demo = false
    @State private var typed = ""
    @State private var wrong = false
    @State private var waited = false

    var body: some View {
        HStack(alignment: .top, spacing: 80) {
            VStack(alignment: .leading, spacing: 30) {
                Crosshair().frame(width: 220, height: 220)
                Text("Astro Rig Monitor").font(.title.bold())
                Text("Shows the guiding, plans and pictures from your Astro Rig Monitor, the free program that watches your ASIAIR and N.I.N.A. rigs on a Mac, PC, Raspberry Pi or NAS.")
                    .font(.callout).foregroundStyle(Theme.text2)
                Text("Nothing here changes a rig.").font(.callout).foregroundStyle(Theme.muted)
            }
            .frame(width: 640)
            VStack(alignment: .leading, spacing: 26) {
                Text("Choose your monitor").font(.title3.bold())
                if finder.found.isEmpty {
                    HStack(spacing: 16) {
                        if !waited { ProgressView() }
                        Text(finder.problem ?? (waited ? "Still looking on your network…" : "Looking on your network…")).foregroundStyle(Theme.text2)
                    }
                    .font(.callout)
                    .task { try? await Task.sleep(for: .seconds(8)); waited = true }
                    if waited {
                        HStack(alignment: .center, spacing: 28) {
                            QRCode(text: "https://astroimagingtools.com/arm").frame(width: 150, height: 150)
                            VStack(alignment: .leading, spacing: 8) {
                                Text("No monitor found on this network.").font(.callout.weight(.semibold))
                                Text("This app needs the free Astro Rig Monitor running on a Mac, Windows PC, Raspberry Pi or NAS on your network. Get it at astroimagingtools.com/arm (scan the code with your phone).")
                                    .font(.caption).foregroundStyle(Theme.text2)
                                    .fixedSize(horizontal: false, vertical: true)
                            }
                        }
                        .padding(20).background(Theme.row, in: RoundedRectangle(cornerRadius: 16))
                    }
                }
                ForEach(finder.found) { m in
                    Button {
                        monitor = m.url.absoluteString
                    } label: {
                        Label("\(m.name) (\(m.url.host ?? ""))", systemImage: "scope")
                    }
                }
                Text("Or type its address, as shown under Open on Your Phone… in the Mac or Windows menu:")
                    .font(.callout).foregroundStyle(Theme.text2)
                    .fixedSize(horizontal: false, vertical: true)
                TextField("192.168.1.10:8080", text: $typed)
                    .keyboardType(.URL)
                    .onSubmit(useTyped)
                Button("Connect", action: useTyped)
                if wrong { Text("That isn't an address.").foregroundStyle(Theme.amber).font(.callout) }
                Divider().padding(.vertical, 4)
                Button("Try the Demo") { demo = true }
                Text("Made-up rigs, to see how it looks.").font(.caption).foregroundStyle(Theme.muted)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .padding(60)
        .onAppear { finder.start() }
        .onDisappear { finder.stop() }
    }

    private func useTyped() {
        if let u = monitorURL(typed) { monitor = u.absoluteString; wrong = false } else { wrong = true }
    }
}

/// The suite's crosshair, as on the app icon.
struct Crosshair: View {
    var body: some View {
        GeometryReader { g in
            let s = min(g.size.width, g.size.height)
            let lw = s * 0.09
            ZStack {
                Circle().stroke(Theme.green, lineWidth: lw).frame(width: s * 0.72, height: s * 0.72)
                ForEach(0..<4) { i in
                    Rectangle().fill(Theme.green).frame(width: lw, height: s * 0.26)
                        .offset(y: -s * 0.36)
                        .rotationEffect(.degrees(Double(i) * 90))
                }
            }
            .frame(width: g.size.width, height: g.size.height)
        }
    }
}

// MARK: - Rigs: the layout follows how many rigs there are
//   1: one big card · 2–3: tall cards side by side · 4: 2 × 2 · 5–6: 3 × 2 compact · 7 or more: 4 across, compact

enum CardStyle { case hero, tall, wide, compact }

struct GridLayout {
    let columns: Int, style: CardStyle, maxPic: CGFloat
    static func forCount(_ n: Int) -> GridLayout {
        switch n {
        case ...1: GridLayout(columns: 1, style: .hero, maxPic: 480)
        case 2: GridLayout(columns: 2, style: .tall, maxPic: 260)
        case 3: GridLayout(columns: 3, style: .tall, maxPic: 280)
        case 4: GridLayout(columns: 2, style: .wide, maxPic: 190)
        case 5, 6: GridLayout(columns: 3, style: .compact, maxPic: 170)
        default: GridLayout(columns: 4, style: .compact, maxPic: 170)
        }
    }
}

/// "Guiding · 2 h 7 m", as the iPhone and web page say it.
func statusText(_ row: RowInfo, _ s: RigState?, now: Double) -> String {
    let running = s?.state == "guiding" || (s?.isTracker == true && s?.armed == true)
    let since: Double? = row.look == "fault" ? nil
        : ["warn", "alert"].contains(row.look) ? s?.since
        : running ? s?.guiding_since : nil
    return row.text + (since.map { " · " + elapsed(now - $0) } ?? "")
}

func skyText(_ info: SkyInfo?, now: Double) -> String {
    if info?.ok == false { return "All-sky camera not answering" }
    if let t = info?.image_ts ?? info?.ts { return "Sky, \(elapsed(now - t)) old" }
    return "Sky"
}

struct Dashboard: View {
    @EnvironmentObject private var feed: MonitorFeed
    @State private var fullSky: PicItem?
    let safeW: CGFloat = 1760, gap: CGFloat = 48, gridH: CGFloat = 730

    var body: some View {
        TimelineView(.periodic(from: .now, by: 5)) { _ in
            let now = feed.now
            let rigs = feed.rigs
            VStack(alignment: .leading, spacing: 30) {
                topBar(rigs, now: now)
                if rigs.isEmpty {
                    waiting.frame(maxWidth: .infinity, maxHeight: .infinity)
                } else {
                    grid(rigs, now: now)
                }
            }
        }
        .fullScreenCover(item: $fullSky) { FullPicture(url: $0.url) }
    }

    var waiting: some View {
        VStack(spacing: 20) {
            switch feed.link {
            case .failed(let why):
                Image(systemName: "wifi.exclamationmark").font(.system(size: 80)).foregroundStyle(Theme.amber)
                Text(why).font(.title3)
                Text("Is the monitor running? Settings → Choose Another Monitor to change the address.").foregroundStyle(Theme.text2)
            default:
                ProgressView()
                Text("Connecting to the monitor…").foregroundStyle(Theme.text2)
            }
        }
    }

    @ViewBuilder func topBar(_ rigs: [RigEntry], now: Double) -> some View {
        let rows = rigs.map { RowInfo($0.state, beat: feed.heartbeat?.ts, now: now) }
        let armed = rigs.filter { $0.state?.armed == true }.count
        let alerts = rows.filter { $0.look == "alert" || $0.look == "fault" }.count, warns = rows.filter { $0.look == "warn" }.count
        HStack(spacing: 24) {
            // the name and mark in green at the left, the link at the right, as on the iPad
            HStack(spacing: 14) {
                Crosshair().frame(width: 40, height: 40)
                Text("Astro Rig Monitor").fontWeight(.bold).foregroundStyle(Theme.accent).fixedSize()
            }
            .accessibilityElement(children: .combine).accessibilityAddTraits(.isHeader)
            Spacer(minLength: 0)
            // each all-sky camera once (rigs that share one share it); select one for it full screen
            ForEach(feed.skyCams()) { cam in
                if let url = feed.skyURL(cam.rig) {
                    Button { fullSky = PicItem(url: url) } label: {
                        HStack(spacing: 14) {
                            RemotePicture(url: feed.skyURL(cam.rig, large: false) ?? url, fill: true)
                                .frame(width: 96, height: 72).clipShape(RoundedRectangle(cornerRadius: 8))
                            VStack(alignment: .leading, spacing: 2) {
                                Text(cam.name).font(.callout.weight(.semibold)).lineLimit(1)
                                Text(cam.rig.skyInfo?.ok == false ? "Not answering" : skyText(cam.rig.skyInfo, now: now)).font(.caption2)
                                    .foregroundStyle(cam.rig.skyInfo?.ok == false ? Theme.amber : Theme.muted).lineLimit(1)
                            }
                        }
                        .padding(8).padding(.trailing, 10)
                        .frame(maxWidth: 360, alignment: .leading)
                    }
                    .buttonStyle(.card)
                }
            }
            Text(["\(armed) armed", alerts > 0 ? "\(alerts) ALERT" : nil, warns > 0 ? "\(warns) WARN" : nil]
                    .compactMap { $0 }.joined(separator: " · "))
                .font(.callout).foregroundStyle(Theme.text2).lineLimit(1).fixedSize()
            HStack(spacing: 10) {
                Circle().fill(linkColor).frame(width: 16)
                Text(linkWord).foregroundStyle(Theme.text2).fixedSize()
            }
        }
        .font(.callout)
    }

    var linkWord: String {
        switch feed.link {
        case .live: feed.showsDemo ? "Demo" : "Live"
        case .connecting: "Connecting"
        case .failed: "Offline"
        case .off: "Off"
        }
    }
    var linkColor: Color {
        switch feed.link {
        case .live: Theme.green
        case .connecting: Theme.amber
        case .failed: Theme.red
        case .off: Theme.grey
        }
    }

    @ViewBuilder func grid(_ rigs: [RigEntry], now: Double) -> some View {
        let L = GridLayout.forCount(rigs.count)
        let rows = Int(ceil(Double(rigs.count) / Double(L.columns)))
        let cardW = (safeW - gap * CGFloat(L.columns - 1)) / CGFloat(L.columns)
        let cardH = rows <= 2 ? (gridH - gap * CGFloat(rows - 1)) / CGFloat(rows) : (gridH - gap) / 2
        let g = LazyVGrid(columns: Array(repeating: GridItem(.fixed(cardW), spacing: gap), count: L.columns), spacing: gap) {
            ForEach(rigs) { rig in
                NavigationLink(value: rig.id) {
                    RigCard(rig: rig, style: L.style, width: cardW, maxPic: L.maxPic, now: now)
                        .frame(width: cardW, height: cardH)
                }
                .buttonStyle(.card)
            }
        }
        if rows > 2 { ScrollView { g.padding(.vertical, 20) }.scrollClipDisabled() } else { g }
    }
}

/// A picture from the monitor (or the demo), shown whole on black unless `fill`.
struct RemotePicture: View {
    var url: URL
    var fill = false
    var body: some View {
        AsyncImage(url: url, transaction: Transaction(animation: nil)) { phase in
            switch phase {
            case .success(let img):
                if fill { img.resizable().aspectRatio(contentMode: .fill) }
                else { img.resizable().aspectRatio(contentMode: .fit) }
            case .failure: Image(systemName: "photo").font(.title).foregroundStyle(Theme.grey)
            default: Color.black.opacity(0.3)
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .background(Color.black)
    }
}

struct RigCard: View {
    @EnvironmentObject private var feed: MonitorFeed
    let rig: RigEntry, style: CardStyle, width: CGFloat, maxPic: CGFloat, now: Double
    var s: RigState? { rig.state }
    var row: RowInfo { RowInfo(rig.state, beat: feed.heartbeat?.ts, now: now) }
    var tracker: Bool { s?.isTracker == true }
    var pad: CGFloat { style == .compact ? 20 : 26 }
    var inner: CGFloat { width - 10 - pad * 2 }
    var figureSize: CGFloat { switch style { case .hero: 120; case .tall: 76; case .wide: 64; case .compact: 46 } }
    var roomy: Bool { width > 700 }
    var idle: Bool { row.figure == nil && s?.app?.plan?.target == nil }

    var body: some View {
        HStack(spacing: 0) {
            Theme.stripe(row.look).frame(width: 10)
            VStack(alignment: .leading, spacing: style == .compact ? 10 : 16) {
                header
                switch style {
                case .hero:
                    HStack(alignment: .top, spacing: 40) {
                        picture(share: 0.55)
                        VStack(alignment: .leading, spacing: 24) { details; trend.frame(maxHeight: .infinity) }
                            .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
                    }
                case .wide:
                    HStack(alignment: .top, spacing: 24) {
                        picture(share: 0.5)
                        details.frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
                    }
                    .frame(height: picH(0.5))
                case .tall:
                    picture(share: 1)
                    if idle { Spacer() } else {
                        details
                        trend.frame(maxHeight: .infinity)
                    }
                case .compact:
                    picture(share: 1)
                    Spacer(minLength: 0)
                    line
                }
            }
            .padding(pad)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        .background(row.look == "alert" ? Theme.rowAlert : Theme.row)
    }

    var header: some View {
        HStack(alignment: .firstTextBaseline) {
            VStack(alignment: .leading, spacing: 4) {
                Text(rig.name).font(style == .compact ? .headline : (style == .hero ? .title2.bold() : .title3.bold())).lineLimit(1)
                let bad = ["warn", "alert", "fault"].contains(row.look)
                Text(statusText(row, s, now: now)).font(style == .compact ? .caption : .callout).lineLimit(1)
                    .foregroundStyle(bad ? Theme.figure(row.look == "fault" ? "alert" : row.look) : Theme.text2)
            }
            Spacer(minLength: 8)
            HStack(alignment: .top, spacing: 2) {
                Text(row.figure ?? "--")
                    .font(.system(size: tracker ? figureSize * 0.55 : figureSize, weight: .semibold, design: .rounded).monospacedDigit())
                    .foregroundStyle(row.figure == nil ? Theme.grey : Theme.figure(row.look)).lineLimit(1).minimumScaleFactor(0.6)
                if !tracker && row.figure != nil {
                    Text("″").font(style == .compact ? .callout : .title3).foregroundStyle(Theme.muted)
                }
            }
        }
    }

    // The last sub, filling a 3:2 box as on the iPad (the rig's page opens it whole); the sky is in the
    // top bar, each camera once
    func picH(_ share: CGFloat) -> CGFloat { min(maxPic, inner * share / 1.5) }
    @ViewBuilder func picture(share: CGFloat) -> some View {
        let h = picH(share)
        Group {
            if let url = feed.subURL(rig), let at = rig.subAt {
                RemotePicture(url: url, fill: true).frame(width: h * 1.5, height: h).clipped()
                    .overlay(alignment: .bottomLeading) {
                        Text("Last sub, \(elapsed(now - at)) ago").font(.caption2)
                            .padding(.horizontal, 8).padding(.vertical, 4)
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .background(LinearGradient(colors: [.clear, .black.opacity(0.7)], startPoint: .top, endPoint: .bottom))
                            .foregroundStyle(.white.opacity(0.9))
                    }
            } else {
                Color.black.opacity(0.35).overlay {
                    Text(tracker ? "No sub preview" : "No last sub").font(.callout).foregroundStyle(Theme.muted)
                }
            }
        }
        .frame(width: h * 1.5, height: h)
        .clipShape(RoundedRectangle(cornerRadius: 10))
        .frame(maxWidth: style == .wide || style == .hero ? nil : .infinity, alignment: .leading)
    }

    @ViewBuilder var details: some View {
        VStack(alignment: .leading, spacing: 10) {
            if tracker {
                let t = s?.tracker
                let f = Group {
                    if let n = t?.stars { fact("Stars", "\(n)") }
                    if let z = t?.star_size { fact("Size", String(format: "%.1f″", z)) }
                    if let r = t?.remaining_s { fact("Left", elapsed(r)) }
                }
                if style == .wide { VStack(alignment: .leading, spacing: 10) { f } } else { HStack(spacing: 24) { f } }
            } else {
                if let target = s?.planTarget {
                    Text(target).font(.callout.weight(.medium)).lineLimit(2)
                    HStack(spacing: 10) {
                        if let f = s?.app?.filter { Text(f).foregroundStyle(Theme.text2) }
                        if let frac = s?.planFraction, let p = s?.app?.plan {
                            ProgressView(value: frac)
                            Text("\(p.target_done ?? 0)/\(p.target_total ?? 0)").font(.caption).foregroundStyle(Theme.text2).fixedSize()
                        } else if let n = s?.app?.plan?.target_done {
                            Text("\(n) tonight").foregroundStyle(Theme.text2)
                        }
                    }
                }
                if style == .wide { Spacer(minLength: 0) }
                if let sc = s?.screen, row.figure != nil {
                    HStack(spacing: 22) {
                        if let v = sc.ra { pair("RA", String(format: "%.2f", v), Theme.ra) }
                        if let v = sc.dec { pair("Dec", String(format: "%.2f", v), Theme.dec) }
                        if style != .wide && roomy {
                            if let v = sc.peak { pair("Peak", String(format: "%.2f", v), Theme.text) }
                            if let v = s?.snr { pair("SNR", String(format: "%.0f", v), Theme.text) }
                        }
                    }
                    .fixedSize()
                }
            }
        }
        .font(.callout)
    }

    @ViewBuilder var trend: some View {
        if !tracker, let t = rig.trend {
            VStack(alignment: .leading, spacing: 6) {
                HStack {
                    Text("Last 10 minutes")
                    Spacer()
                    if let w = s?.thresholds?.warn, let a = s?.thresholds?.alert {
                        Text(String(format: "warn %.2f″ · alert %.2f″", w, a))
                    }
                }
                .font(.caption).foregroundStyle(Theme.muted)
                TrendChart(trend: t, warn: s?.thresholds?.warn, alert: s?.thresholds?.alert)
            }
        } else { Spacer() }
    }

    var line: some View {
        HStack(spacing: 14) {
            if tracker {
                if let n = s?.tracker?.stars { Text("Stars \(n)") }
                if let z = s?.tracker?.star_size { Text(String(format: "Size %.1f″", z)) }
            } else if let target = s?.planTarget {
                Text(target).lineLimit(1)
                Spacer(minLength: 4)
                if let v = s?.screen?.ra, row.figure != nil { Text(String(format: "%.2f", v)).foregroundStyle(Theme.ra) }
                if let v = s?.screen?.dec, row.figure != nil { Text(String(format: "%.2f", v)).foregroundStyle(Theme.dec) }
            } else {
                Text(row.figure == nil ? "Not guiding" : "")
            }
        }
        .font(.caption).foregroundStyle(Theme.text2)
    }

    func fact(_ k: String, _ v: String) -> some View {
        HStack(spacing: 8) { Text(k).foregroundStyle(Theme.text2); Text(v) }
    }
    func pair(_ k: String, _ v: String, _ c: Color) -> some View {
        HStack(spacing: 6) { Text(k).foregroundStyle(Theme.text2); Text(v).foregroundStyle(c).monospacedDigit() }
    }
}

/// The last 10 minutes of total RMS, with the warn and alert lines.
struct TrendChart: View {
    var trend: Trend
    var warn, alert: Double?
    var body: some View {
        let pts = trend.total.enumerated().compactMap { i, v in v.map { (i, $0) } }
        let top = max(alert.map { $0 * 1.25 } ?? 0, (pts.map(\.1).max() ?? 0) * 1.1, 0.5)
        Chart {
            ForEach(pts, id: \.0) { i, v in
                LineMark(x: .value("t", i), y: .value("RMS", min(v, top))).foregroundStyle(.white.opacity(0.75))
                    .interpolationMethod(.catmullRom)
            }
            if let warn { RuleMark(y: .value("warn", warn)).foregroundStyle(Theme.amber.opacity(0.6)).lineStyle(StrokeStyle(lineWidth: 1, dash: [4, 4])) }
            if let alert { RuleMark(y: .value("alert", alert)).foregroundStyle(Theme.red.opacity(0.6)).lineStyle(StrokeStyle(lineWidth: 1, dash: [4, 4])) }
        }
        .chartXScale(domain: 0...max(1, trend.total.count - 1))
        .chartYScale(domain: 0...top).chartXAxis(.hidden).chartYAxis(.hidden)
    }
}

// MARK: - A rig's page

struct RigPage: View {
    @EnvironmentObject private var feed: MonitorFeed
    let id: String
    var back: () -> Void = {}
    @State private var full: PicItem?
    @State private var confirm = false
    @State private var problem: String?

    var body: some View {
        TimelineView(.periodic(from: .now, by: 5)) { _ in
            let now = feed.now
            if let rig = feed.rigs.first(where: { $0.id == id }) {
                content(rig, now: now)
            } else {
                Text("This rig isn't on the monitor any more.").foregroundStyle(Theme.text2)
            }
        }
        .fullScreenCover(item: $full) { FullPicture(url: $0.url) }
        .alert("Couldn't change alerts", isPresented: Binding(get: { problem != nil }, set: { if !$0 { problem = nil } })) {
            Button("OK") {}
        } message: { Text(problem ?? "") }
    }

    @ViewBuilder func content(_ rig: RigEntry, now: Double) -> some View {
        let s = rig.state
        let row = RowInfo(s, beat: feed.heartbeat?.ts, now: now)
        let tracker = s?.isTracker == true
        HStack(alignment: .top, spacing: 48) {
            VStack(alignment: .leading, spacing: 28) {
                HStack(alignment: .center, spacing: 18) {
                    Text(rig.name).font(.title2.bold()).lineLimit(1).minimumScaleFactor(0.6)
                    Text(s?.armed == true ? "ARMED" : "DISARMED").font(.caption.bold()).fixedSize()
                        .padding(.horizontal, 12).padding(.vertical, 5)
                        .background(s?.armed == true ? Theme.stripe(row.look) : Theme.grey, in: RoundedRectangle(cornerRadius: 8))
                    Text(statusText(row, s, now: now)).font(.title3)
                        .foregroundStyle(["warn", "alert", "fault"].contains(row.look) ? Theme.figure(row.look == "fault" ? "alert" : row.look) : Theme.text2)
                        .lineLimit(1)
                    Spacer()
                    Text((row.figure ?? "--") + (row.figure != nil && !tracker ? "″" : ""))
                        .font(.system(size: tracker ? 64 : 96, weight: .semibold, design: .rounded).monospacedDigit())
                        .foregroundStyle(row.figure == nil ? Theme.grey : Theme.figure(row.look))
                }
                if tracker {
                    trackerPanel(rig)
                } else {
                    guidePanel(rig)
                }
                stats(rig, now: now)
            }
            VStack(spacing: 20) {
                Button { back() } label: { Label("All Rigs", systemImage: "chevron.left") }
                    .padding(.bottom, 16)
                if let url = feed.subURL(rig), let at = rig.subAt {
                    picButton(url, "Last sub, \(elapsed(now - at)) ago")
                }
                if let url = feed.skyURL(rig) {
                    let name = rig.skyInfo?.name.map { "\($0) sky" } ?? "Sky"
                    picButton(url, skyText(rig.skyInfo, now: now).replacingOccurrences(of: "Sky", with: name))
                }
                if s?.armed == true {
                    Button { confirm = true } label: { Label("Disarm Alerts", systemImage: "bell.slash") }
                        .confirmationDialog("Turn off alerts for \(rig.name)?", isPresented: $confirm, titleVisibility: .visible) {
                            Button("Disarm", role: .destructive) { Task { problem = await feed.setArmed(rig, false) } }
                        } message: { Text("Only the monitor's alerts change; nothing is sent to the rig.") }
                } else if s != nil {
                    Button { Task { problem = await feed.setArmed(rig, true) } } label: { Label("Arm Alerts", systemImage: "bell") }
                }
            }
            .frame(width: 500)
            .padding(.top, 30)
        }
    }

    @ViewBuilder func guidePanel(_ rig: RigEntry) -> some View {
        let h = rig.history
        let n0 = h?.n0 ?? 0
        let ra = Array((h?.ra ?? []).enumerated()), dec = Array((h?.dec ?? []).enumerated())
        let peak = ((h?.ra ?? []) + (h?.dec ?? [])).compactMap { $0.map(abs) }.max() ?? 0
        let lim = max(2, (peak * 1.15).rounded(.up))
        VStack(alignment: .leading, spacing: 14) {
            HStack {
                Text("Last \(h?.ra.count ?? 0) frames")
                Spacer()
                if let sc = rig.state?.screen {
                    if let v = sc.ra { Text(String(format: "RA %.2f″", v)).foregroundStyle(Theme.ra) }
                    if let v = sc.dec { Text(String(format: "Dec %.2f″", v)).foregroundStyle(Theme.dec) }
                    if let v = sc.peak { Text(String(format: "Peak %.2f″", v)).foregroundStyle(Theme.text2) }
                }
            }
            .font(.callout)
            Chart {
                ForEach(h?.dither ?? [], id: \.self) { n in
                    RectangleMark(xStart: .value("n", n - n0), xEnd: .value("n", n - n0 + 3),
                                  yStart: .value("v", -lim), yEnd: .value("v", lim))
                        .foregroundStyle(.white.opacity(0.08))
                }
                ForEach(ra, id: \.offset) { i, v in
                    if let v { LineMark(x: .value("n", i), y: .value("RA", v), series: .value("s", "RA")).foregroundStyle(Theme.ra) }
                }
                ForEach(dec, id: \.offset) { i, v in
                    if let v { LineMark(x: .value("n", i), y: .value("Dec", v), series: .value("s", "Dec")).foregroundStyle(Theme.dec) }
                }
                RuleMark(y: .value("0", 0)).foregroundStyle(.white.opacity(0.2))
            }
            .chartXScale(domain: 0...max(99, ra.count - 1))
            .chartYScale(domain: -lim...lim).chartXAxis(.hidden)
            .frame(height: 280)
        }
        .padding(24).background(.white.opacity(0.06), in: RoundedRectangle(cornerRadius: 20))
    }

    @ViewBuilder func trackerPanel(_ rig: RigEntry) -> some View {
        let sizes = (rig.history?.size ?? []).enumerated().compactMap { i, v in v.map { (i, $0) } }
        VStack(alignment: .leading, spacing: 14) {
            Text("Star size per frame").font(.callout)
            if sizes.isEmpty {
                Text("No frames yet.").foregroundStyle(Theme.muted).frame(height: 300)
            } else {
                Chart {
                    ForEach(sizes, id: \.0) { i, v in
                        LineMark(x: .value("frame", i), y: .value("size", v)).foregroundStyle(.white.opacity(0.8))
                        PointMark(x: .value("frame", i), y: .value("size", v)).foregroundStyle(.white.opacity(0.8)).symbolSize(30)
                    }
                }
                .chartXAxis(.hidden)
                .frame(height: 300)
            }
        }
        .padding(24).background(.white.opacity(0.06), in: RoundedRectangle(cornerRadius: 20))
    }

    @ViewBuilder func stats(_ rig: RigEntry, now: Double) -> some View {
        let s = rig.state
        var cells: [(String, String)] = []
        if let t = s?.planTarget { cells.append(("Target", t)) }
        if let p = s?.app?.plan, let total = p.target_total, total > 0 { cells.append(("Subs", "\(p.target_done ?? 0)/\(total)")) }
        else if let n = s?.app?.plan?.target_done { cells.append(("Subs tonight", "\(n)")) }
        if let f = s?.app?.filter { cells.append(("Filter", f)) }
        if let v = s?.snr { cells.append(("SNR", String(format: "%.0f", v))) }
        if let w = s?.thresholds?.warn, let a = s?.thresholds?.alert { cells.append(("Warn / alert", String(format: "%.2f / %.2f", w, a))) }
        if let d = s?.dithers { cells.append(("Dithers", "\(d)")) }
        if let g = s?.guiding_since, s?.state == "guiding" { cells.append(("Guiding for", elapsed(now - g))) }
        if let t = s?.tracker {
            if let n = t.stars { cells.append(("Stars", "\(n)")) }
            if let z = t.star_size { cells.append(("Star size", String(format: "%.1f″", z))) }
            if let r = t.remaining_s { cells.append(("Left", elapsed(r))) }
            if let p = t.plan { cells.append(("Run", p)) }
        }
        if let d = s?.dew, d.online == true, let sp = d.spread {
            cells.append(("Dew spread", String(format: "%.1f °C", sp)))
        }
        let rows = stride(from: 0, to: cells.count, by: 5).map { Array(cells[$0..<min($0 + 5, cells.count)]) }
        return Grid(alignment: .leading, horizontalSpacing: 48, verticalSpacing: 18) {
            ForEach(rows.indices, id: \.self) { r in
                GridRow {
                    ForEach(rows[r], id: \.0) { k, v in
                        VStack(alignment: .leading, spacing: 4) {
                            Text(k).font(.caption).foregroundStyle(Theme.muted)
                            Text(v).font(.title3.weight(.semibold)).lineLimit(1)
                        }
                    }
                }
            }
        }
    }

    func picButton(_ url: URL, _ caption: String) -> some View {
        Button { full = PicItem(url: url) } label: {
            RemotePicture(url: url, fill: true).frame(width: 440, height: 248).clipped()
            Text(caption).font(.callout)
        }
        .buttonStyle(.borderless)
    }
}

struct FullPicture: View {
    let url: URL
    var body: some View {
        RemotePicture(url: url).ignoresSafeArea()
    }
}

// MARK: - All-Sky: each camera once, with the rigs that share it

struct SkyTab: View {
    @EnvironmentObject private var feed: MonitorFeed
    @State private var full: PicItem?
    var body: some View {
        TimelineView(.periodic(from: .now, by: 10)) { _ in
            let now = feed.now
            let cams = feed.skyCams()
            if cams.isEmpty {
                Text("No all-sky cameras on this monitor. Add one to a rig in the monitor's settings.")
                    .foregroundStyle(Theme.text2)
            } else {
                ScrollView(.horizontal) {
                    HStack(spacing: 60) {
                        ForEach(cams) { cam in
                            if let url = feed.skyURL(cam.rig) {
                                Button { full = PicItem(url: url) } label: { card(cam, url: url, now: now, width: cams.count == 1 ? 1240 : 820) }
                                    .buttonStyle(.card)
                            }
                        }
                    }
                    .padding(40)
                    .containerRelativeFrame(.horizontal, alignment: cams.count == 1 ? .center : .leading) { w, _ in max(w, CGFloat(cams.count) * 880 + 20) }
                }
                .scrollClipDisabled()
            }
        }
        .fullScreenCover(item: $full) { FullPicture(url: $0.url) }
    }

    func card(_ cam: MonitorFeed.SkyCam, url: URL, now: Double, width: CGFloat) -> some View {
        ZStack(alignment: .bottomLeading) {
            RemotePicture(url: url, fill: true).frame(width: width, height: 640).clipped()
            VStack(alignment: .leading, spacing: 8) {
                Text(cam.name).font(.title2.bold())
                Text(skyText(cam.rig.skyInfo, now: now).replacingOccurrences(of: "Sky", with: "All-sky camera"))
                    .font(.callout).foregroundStyle(Theme.text2)
                let here = feed.rigs.filter { cam.rigNames.contains($0.name) && $0.skyAt != nil }
                LazyVGrid(columns: [GridItem(.adaptive(minimum: 240), spacing: 20, alignment: .leading)], alignment: .leading, spacing: 8) {
                    ForEach(here) { r in
                        let row = RowInfo(r.state, beat: feed.heartbeat?.ts, now: now)
                        HStack(spacing: 8) {
                            Circle().fill(Theme.stripe(row.look)).frame(width: 14)
                            Text([r.name, row.figure].compactMap { $0 }.joined(separator: " ")).lineLimit(1)
                        }
                    }
                }
                .font(.callout)
            }
            .padding(28).frame(maxWidth: .infinity, alignment: .leading)
            .background(LinearGradient(colors: [.clear, .black.opacity(0.85)], startPoint: .top, endPoint: .bottom))
        }
        .frame(width: width, height: 640)
    }
}

// MARK: - Last Subs: a big picture and a shelf, like the TV app

struct SubsTab: View {
    @EnvironmentObject private var feed: MonitorFeed
    @FocusState private var focused: String?
    @State private var full: PicItem?
    var body: some View {
        let subs = feed.rigs.filter { $0.subAt != nil }
        if subs.isEmpty {
            Text("No last subs yet. The monitor shows them for N.I.N.A. rigs with nina_url and ASIAIR rigs with share set.")
                .foregroundStyle(Theme.text2).padding(80)
        } else {
            let hero = subs.first { $0.id == focused } ?? subs[0]
            VStack(alignment: .leading, spacing: 30) {
                Spacer()
                VStack(alignment: .leading, spacing: 8) {
                    Text(hero.state?.planTarget ?? hero.name).font(.largeTitle.bold())
                    Text(caption(hero)).font(.title3).foregroundStyle(Theme.text2)
                }
                ScrollView(.horizontal) {
                    HStack(spacing: 48) {
                        ForEach(subs) { r in
                            Button { if let u = feed.subURL(r) { full = PicItem(url: u) } } label: {
                                if let u = feed.subURL(r) { RemotePicture(url: u, fill: true).frame(width: 360, height: 220).clipped() }
                                Text(r.name)
                            }
                            .buttonStyle(.borderless).focused($focused, equals: r.id)
                        }
                    }
                    .padding(.vertical, 30)
                }
                .scrollClipDisabled()
            }
            .padding(.bottom, 20)
            .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .bottomLeading)
            .background {
                if let u = feed.subURL(hero) {
                    RemotePicture(url: u, fill: true).clipped()
                        .overlay(LinearGradient(colors: [.clear, .black.opacity(0.9)], startPoint: .center, endPoint: .bottom))
                        .ignoresSafeArea()
                }
            }
            .fullScreenCover(item: $full) { FullPicture(url: $0.url) }
        }
    }

    func caption(_ r: RigEntry) -> String {
        var parts = [r.name]
        if let f = r.state?.app?.filter { parts.append(f) }
        if let p = r.state?.app?.plan, let t = p.target_total, t > 0 { parts.append("sub \(p.target_done ?? 0) of \(t)") }
        if let at = r.subAt { parts.append("\(elapsed(feed.now - at)) ago") }
        return parts.joined(separator: " · ")
    }
}

// MARK: - Settings

struct SettingsTab: View {
    @EnvironmentObject private var feed: MonitorFeed
    @AppStorage("Monitor") private var monitor = ""
    @AppStorage("Demo") private var demo = false
    @AppStorage("KeepAwake") private var keepAwake = true
    @AppStorage("AlertCover") private var alertCover = true
    var body: some View {
        HStack(alignment: .top, spacing: 80) {
            Crosshair().frame(width: 360, height: 360).frame(width: 600, height: 600)
            List {
                Section("Monitor") {
                    LabeledContent("Address", value: demo ? "Demo" : (monitorURL(monitor).map { "\($0.host ?? ""):\($0.port ?? 80)" } ?? "None"))
                    LabeledContent("Version", value: feed.showsDemo ? "Demo" : (feed.version ?? "–"))
                    LabeledContent("Status", value: linkText)
                    Button("Choose Another Monitor…") { demo = false; monitor = "" }
                }
                Section("Screen") {
                    Toggle("Keep Screen On", isOn: $keepAwake)
                }
                Section("Alerts") {
                    Toggle("Full Screen on ALERT", isOn: $alertCover)
                }
                Section("The monitor") {
                    HStack(alignment: .center, spacing: 28) {
                        QRCode(text: "https://astroimagingtools.com/arm").frame(width: 130, height: 130)
                        Text("This app shows what the free Astro Rig Monitor sees. It runs on a Mac, Windows PC, Raspberry Pi or NAS on your network. Get it and its guides at astroimagingtools.com/arm (scan the code with your phone).")
                            .font(.caption).foregroundStyle(Theme.text2).fixedSize(horizontal: false, vertical: true)
                    }
                    .padding(.vertical, 8)
                    .focusable()
                }
                Section { } footer: {
                    Text("Nothing here changes a rig. Arm and Disarm only switch alerts.\nAstro Rig Monitor for Apple TV \(Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? "")")
                }
            }
        }
    }
    var linkText: String {
        switch feed.link {
        case .live: return "Connected"
        case .connecting: return "Connecting"
        case .failed(let why): return why
        case .off: return "Off"
        }
    }
}

// MARK: - A rig goes to ALERT: full screen, over whatever tab is showing

struct AlertCover: View {
    @EnvironmentObject private var feed: MonitorFeed
    let id: String
    let open: () -> Void
    @Environment(\.dismiss) private var dismiss
    var body: some View {
        let rig = feed.rigs.first { $0.id == id }
        let s = rig?.state
        let row = RowInfo(s, beat: feed.heartbeat?.ts, now: feed.now)
        ZStack {
            Color(red: 0.25, green: 0.04, blue: 0.04).ignoresSafeArea()
            VStack(spacing: 34) {
                Image(systemName: "exclamationmark.triangle.fill").font(.system(size: 110)).foregroundStyle(Theme.red)
                Text("\(rig?.name ?? id): \(row.text)").font(.system(size: 76, weight: .bold)).multilineTextAlignment(.center)
                Text([row.figure.map { s?.isTracker == true ? "Frame \($0)" : "RMS \($0)″" }, s?.planTarget].compactMap { $0 }.joined(separator: " · "))
                    .font(.title3).foregroundStyle(Theme.text2)
                HStack(spacing: 40) {
                    Button { open() } label: { Label("Open \(rig?.name ?? "Rig")", systemImage: "scope") }
                    Button("Dismiss") { dismiss() }
                }
                .padding(.top, 30)
            }
            .padding(80)
        }
    }
}

/// A QR code for a web address, black on white (the Apple TV has no browser: the phone opens it).
struct QRCode: View {
    let text: String
    var body: some View {
        if let img = Self.make(text) {
            Image(uiImage: img).interpolation(.none).resizable().scaledToFit()
                .padding(10).background(.white, in: RoundedRectangle(cornerRadius: 8))
        }
    }
    static func make(_ text: String) -> UIImage? {
        let f = CIFilter.qrCodeGenerator()
        f.message = Data(text.utf8)
        f.correctionLevel = "M"
        guard let out = f.outputImage,
              let cg = CIContext().createCGImage(out, from: out.extent) else { return nil }
        return UIImage(cgImage: cg)
    }
}
