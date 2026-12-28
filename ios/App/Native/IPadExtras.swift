// iPad extras: a sidebar of rigs (the iPad's own two-column layout), a long-press menu on each rig,
// and keyboard shortcuts. The phone keeps its single column.

import SwiftUI

/// Picks a rig in the sidebar, when the sidebar is showing (otherwise cards push the rig page).
struct SelectRigKey: EnvironmentKey { static let defaultValue: ((String) -> Void)? = nil }
extension EnvironmentValues {
    var selectRig: ((String) -> Void)? {
        get { self[SelectRigKey.self] }
        set { self[SelectRigKey.self] = newValue }
    }
}

/// Keyboard commands, sent from the app's menus to the window.
extension Notification.Name {
    static let armRefresh = Notification.Name("ARMRefresh")
    static let armSettings = Notification.Name("ARMSettings")
    static let armShowRig = Notification.Name("ARMShowRig")      // object: index (0 = all rigs)
}

struct RigCommands: Commands {
    var body: some Commands {
        CommandGroup(after: .toolbar) {
            Button("Refresh") { NotificationCenter.default.post(name: .armRefresh, object: nil) }
                .keyboardShortcut("r")
        }
        CommandGroup(replacing: .appSettings) {
            Button("Settings…") { NotificationCenter.default.post(name: .armSettings, object: nil) }
                .keyboardShortcut(",")
        }
        CommandMenu("Rigs") {
            Button("All Rigs") { NotificationCenter.default.post(name: .armShowRig, object: 0) }
                .keyboardShortcut("0")
            ForEach(1...4, id: \.self) { i in
                Button("Rig \(i)") { NotificationCenter.default.post(name: .armShowRig, object: i) }
                    .keyboardShortcut(KeyEquivalent(Character("\(i)")))
            }
        }
    }
}

/// The sidebar: All rigs, then a line per rig with its level, state and figure.
struct RigSidebar: View {
    @EnvironmentObject var feed: MonitorFeed
    @Binding var selection: String?

    var body: some View {
        TimelineView(.periodic(from: .now, by: 1)) { _ in
            let now = feed.now
            List(selection: $selection) {
                Label("All Rigs", systemImage: "square.grid.2x2")
                    .tag("all")
                    .foregroundStyle(Theme.text)
                Section {
                    ForEach(feed.rigs) { rig in
                        SidebarRigRow(rig: rig, beat: feed.heartbeat?.ts, now: now)
                            .tag(rig.id)
                            .rigContextMenu(rig)
                    }
                } header: {
                    Text("Rigs").foregroundStyle(Theme.muted)
                }
            }
            .listStyle(.sidebar)
            .scrollContentBackground(.hidden)
            .background(Theme.row)
            .navigationTitle("Rig Monitor")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar { ToolbarItem(placement: .principal) { Brand() }.plain() }
        }
    }
}

struct SidebarRigRow: View {
    var rig: RigEntry
    var beat: Double?
    var now: Double

    var body: some View {
        let row = RowInfo(rig.state, beat: beat, now: now)
        HStack(spacing: 10) {
            RoundedRectangle(cornerRadius: 2).fill(Theme.stripe(row.look)).frame(width: 5, height: 34)
            VStack(alignment: .leading, spacing: 2) {
                Text(rig.name).font(.headline).foregroundStyle(Theme.text).lineLimit(1)
                Text(row.text).font(.footnote).foregroundStyle(row.look == "alert" ? Theme.redLt
                    : row.look == "warn" ? Theme.amberLt : Theme.muted).lineLimit(1)
            }
            Spacer(minLength: 4)
            if let f = row.figure {
                Text(f).font(.title3.weight(.semibold).monospacedDigit())
                    .foregroundStyle(row.look == "alert" ? Theme.red : row.look == "warn" ? Theme.amber : Theme.text)
            }
        }
        .padding(.vertical, 2)
    }
}

/// Long-press (or right-click) a rig: open it, Arm or Disarm, see its pictures full screen.
struct RigContextMenu: ViewModifier {
    @EnvironmentObject var feed: MonitorFeed
    @Environment(\.selectRig) private var selectRig
    var rig: RigEntry
    @State private var asking = false
    @State private var pic: URL?

    func body(content: Content) -> some View {
        let armed = rig.state?.armed ?? false
        content
            .contextMenu {
                if let selectRig {
                    Button { selectRig(rig.id) } label: { Label("Open \(rig.name)", systemImage: "arrow.up.forward.square") }
                }
                if let url = feed.subURL(rig) {
                    Button { pic = url } label: { Label("Last Sub", systemImage: "photo") }
                }
                if let url = feed.skyURL(rig) {
                    Button { pic = url } label: { Label("All-Sky Picture", systemImage: "cloud.moon") }
                }
                Divider()
                if armed {
                    Button(role: .destructive) { asking = true } label: { Label("Disarm Alerts", systemImage: "bell.slash") }
                } else {
                    Button { Task { _ = await feed.setArmed(rig, true) } } label: { Label("Arm Alerts", systemImage: "bell") }
                }
            }
            .confirmationDialog("Turn off alerts for \(rig.name)?", isPresented: $asking, titleVisibility: .visible) {
                Button("Disarm", role: .destructive) { Task { _ = await feed.setArmed(rig, false) } }
            } message: {
                Text("They come back on when guiding next starts. Nothing is sent to the rig.")
            }
            .fullScreenCover(item: $pic) { SkyFullView(url: $0) }
    }
}

extension URL: @retroactive Identifiable { public var id: String { absoluteString } }

extension View {
    func rigContextMenu(_ rig: RigEntry) -> some View { modifier(RigContextMenu(rig: rig)) }
}
