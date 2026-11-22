import SwiftUI
import WidgetKit

struct TrayEntry: TimelineEntry {
    let date: Date
    let apps: [Registration]
    var error: String?
}

struct TrayProvider: TimelineProvider {
    func placeholder(in context: Context) -> TrayEntry {
        TrayEntry(date: Date(), apps: StarterApps.manifests.map { Registration(manifest: $0) })
    }
    func getSnapshot(in context: Context, completion: @escaping (TrayEntry) -> Void) {
        completion(context.isPreview ? placeholder(in: context) : load())
    }
    func getTimeline(in context: Context, completion: @escaping (Timeline<TrayEntry>) -> Void) {
        let entry = load()
        completion(Timeline(entries: [entry], policy: .never))
    }
    private func load() -> TrayEntry {
        do { return TrayEntry(date: Date(), apps: try SharedStore.resolve().load().visibleApps) }
        catch { return TrayEntry(date: Date(), apps: [], error: "暂时无法读取应用，请打开 Tray 检查共享存储。") }
    }
}

struct TrayWidgetView: View {
    @Environment(\.widgetFamily) private var family
    let entry: TrayEntry
    var capacity: Int {
        switch family { case .systemSmall: return 1; case .systemMedium: return 4; default: return 8 }
    }
    var body: some View {
        TrayWidgetContent(apps: entry.apps, capacity: capacity, error: entry.error)
            .containerBackground(.background, for: .widget)
            .widgetURL(URL(string: "tray://manage")!)
    }
}

@main struct TrayWidget: Widget {
    var body: some WidgetConfiguration {
        StaticConfiguration(kind: "TrayLauncher", provider: TrayProvider()) { TrayWidgetView(entry: $0) }
            .configurationDisplayName("我的应用")
            .description("集中打开你的个人应用。应用顺序在 Tray 中调整。")
            .supportedFamilies([.systemSmall, .systemMedium, .systemLarge])
    }
}
