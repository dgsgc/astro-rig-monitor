// What can be set on the picture widgets (hold the widget → Edit Widget): whose last sub, which all-sky camera, and
// for the small one, which of the two it shows.

import AppIntents
import WidgetKit

struct RigChoice: AppEntity {
    static let typeDisplayRepresentation: TypeDisplayRepresentation = "Rig"
    static let newest = RigChoice(id: "", name: "Newest from any rig")
    static let defaultQuery = RigQuery()
    var id: String
    var name: String
    var displayRepresentation: DisplayRepresentation { DisplayRepresentation(title: "\(name)") }
}
struct RigQuery: EntityQuery {
    func suggestedEntities() async throws -> [RigChoice] {
        [.newest] + ((await Choices.news())?.rigs.filter { !$0.tracker }.map { RigChoice(id: $0.id, name: $0.name) } ?? [])
    }
    func defaultResult() async -> RigChoice? { .newest }
    func entities(for ids: [String]) async throws -> [RigChoice] {
        let all = News.kept()?.rigs ?? []       // a rig the monitor no longer has keeps its place under its own ID
        return ids.map { id in id.isEmpty ? .newest : RigChoice(id: id, name: all.first { $0.id == id }?.name ?? id) }
    }
}

struct CameraChoice: AppEntity {
    static let typeDisplayRepresentation: TypeDisplayRepresentation = "All-Sky Camera"
    static let same = CameraChoice(id: "", name: "Same place as the sub")
    static let defaultQuery = CameraQuery()
    var id: String
    var name: String
    var displayRepresentation: DisplayRepresentation { DisplayRepresentation(title: "\(name)") }
}
struct CameraQuery: EntityQuery {
    func suggestedEntities() async throws -> [CameraChoice] {
        [.same] + ((await Choices.news())?.skies.map { CameraChoice(id: $0.id, name: $0.name) } ?? [])
    }
    func defaultResult() async -> CameraChoice? { .same }
    func entities(for ids: [String]) async throws -> [CameraChoice] {
        let all = News.kept()?.skies ?? []
        return ids.map { id in id.isEmpty ? .same : CameraChoice(id: id, name: all.first { $0.id == id }?.name ?? "All-sky camera") }
    }
}

private enum Choices {
    static func news() async -> News? { if case .news(let n) = await News.fetch() { n } else { nil } }
}

enum SmallPicture: String, AppEnum {
    case sub, sky
    static let typeDisplayRepresentation: TypeDisplayRepresentation = "Picture"
    static let caseDisplayRepresentations: [SmallPicture: DisplayRepresentation] = [.sub: "Last Sub", .sky: "All-Sky"]
}

struct PictureOptions: WidgetConfigurationIntent {
    static let title: LocalizedStringResource = "Last Sub and Sky"
    static let description = IntentDescription("Choose the rig and the all-sky camera.")

    @Parameter(title: "Picture", default: .sub) var small: SmallPicture
    @Parameter(title: "Last Sub") var rig: RigChoice?
    @Parameter(title: "All-Sky") var camera: CameraChoice?

    var rigID: String? { rig.flatMap { $0.id.isEmpty ? nil : $0.id } }
    var cameraID: String? { camera.flatMap { $0.id.isEmpty ? nil : $0.id } }

    static var parameterSummary: some ParameterSummary {
        When(widgetFamily: .equalTo, .systemSmall) {
            Summary { \.$small; \.$rig; \.$camera }
        } otherwise: {
            Summary { \.$rig; \.$camera }
        }
    }
}
