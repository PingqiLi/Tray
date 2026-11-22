import AppKit
import SwiftUI
import WidgetKit

struct PendingImport: Identifiable {
    let id = UUID()
    var manifest: AppManifest
}

@MainActor final class TrayModel: ObservableObject {
    @Published private(set) var registry = Registry()
    @Published var problem: String?
    @Published var notice: String?
    @Published var pending: PendingImport?
    @Published private(set) var statuses: [String: AppStatus] = [:]
    @Published private(set) var isCheckingStatus = false
    @Published private(set) var lastStatusCheck: Date?
    @Published private(set) var statusRevision = 0
    @Published private(set) var startingApps: Set<String> = []
    private var failedLaunch: AppManifest?
    private var statusCheckID = UUID()
    private let statusSession = AppStatusProbe.makeSession()
    private var store: RegistryStore?
    private var informationCatalog: [String: AppInformation] = [:]
    let preview: Bool

    init(preview: Bool = false) {
        self.preview = preview
        if preview {
            registry = Registry(apps: StarterApps.manifests.map { Registration(manifest: $0) })
            statuses = ["local.codex-pool": .running, "local.guitar-daily": .unreachable,
                        "local.shiguang": .reachable, "local.waylines": .reachable]
            if CommandLine.arguments.contains("--preview-unreachable") {
                for manifest in StarterApps.manifests where manifest.launch.kind == "url" {
                    statuses[manifest.id] = .unreachable
                }
            }
            for manifest in StarterApps.manifests {
                informationCatalog[manifest.id] = AppInformation(project: ProjectInformation(state: "development",
                    repository: RepositoryInformation(webURL: "https://example.invalid/tray/project", branch: "feature/preview", revision: "abcdef1234567", workingTree: "dirty", checkedAt: Date())),
                    deployments: [DeploymentInformation(id: "personal", name: "个人网页", mode: "personal", environment: "production", host: "Ray", runtime: "独立访问网关", launch: manifest.launch, component: "访问入口", version: "示例版本", recordState: "deployed", observedAt: Date())])
            }
            return
        }
        if let url = Bundle.main.url(forResource: "app-information", withExtension: "json"),
           let catalog = try? TrayJSON.read(AppInformationCatalog.self, from: url, maximumBytes: 1_048_576),
           (try? catalog.validate()) != nil { informationCatalog = catalog.apps }
        reload()
    }
    func reload() {
        failedLaunch = nil
        do {
            let resolved = try SharedStore.resolve()
            let loaded = try resolved.load()
            store = resolved; registry = loaded; problem = nil
        } catch { problem = error.localizedDescription; store = nil }
        requestStatusRefresh()
    }
    private func change(_ action: (inout Registry) throws -> Void) {
        do {
            var next = registry; try action(&next)
            if !preview {
                guard let store else { throw TrayError.invalid("共享存储不可用，未保存任何变更。") }
                try store.save(next)
            }
            let targetsChanged = Dictionary(uniqueKeysWithValues: registry.apps.map { ($0.id, $0.manifest.launch) })
                != Dictionary(uniqueKeysWithValues: next.apps.map { ($0.id, $0.manifest.launch) })
            if targetsChanged {
                statuses = statuses.filter { id, _ in
                    let old = registry.apps.first { $0.id == id }?.manifest.launch
                    let new = next.apps.first { $0.id == id }?.manifest.launch
                    return new != nil && old == new
                }
            }
            registry = next; problem = nil
            if targetsChanged { requestStatusRefresh() }
            WidgetCenter.shared.reloadTimelines(ofKind: "TrayLauncher")
        } catch { problem = error.localizedDescription }
    }
    func addStarterApps() {
        change { registry in
            for manifest in StarterApps.manifests where !registry.apps.contains(where: { $0.id == manifest.id }) {
                try registry.register(manifest)
            }
        }
    }
    func move(_ id: String, by offset: Int) {
        change { registry in
            guard let index = registry.apps.firstIndex(where: { $0.id == id }),
                  registry.apps.indices.contains(index + offset) else { return }
            registry.apps.swapAt(index, index + offset)
        }
    }
    func move(_ id: String, to destination: Int) {
        change { $0.move(id, to: destination) }
    }
    func toggle(_ id: String) {
        change { registry in
            if let index = registry.apps.firstIndex(where: { $0.id == id }) { registry.apps[index].visible.toggle() }
        }
    }
    func remove(_ id: String) { change { $0.apps.removeAll { $0.id == id } } }
    func information(for app: Registration) -> AppInformation {
        let current = registry.apps.first(where: { $0.id == app.id }) ?? app
        if let saved = current.manifest.information {
            return informationCatalog[app.id].map { saved.mergingObservations($0) } ?? saved
        }
        return informationCatalog[app.id] ?? AppInformation()
    }
    func saveInformation(_ information: AppInformation, for id: String) -> Bool {
        change { registry in
            try information.validate()
            guard let index = registry.apps.firstIndex(where: { $0.id == id }) else { throw TrayError.invalid("应用已移除。") }
            registry.apps[index].manifest.information = information
        }
        return problem == nil
    }
    func requestStatusRefresh() { statusRevision += 1 }

    func refreshNativeStatuses() {
        for app in registry.apps where app.manifest.launch.kind == "bundleID" {
            statuses[app.id] = AppStatusProbe.nativeStatus(bundleID: app.manifest.launch.value)
        }
    }

    func refreshStatuses() async {
        // --preview and exported images use fixture data, never live probes.
        guard !preview else { return }
        let checkID = UUID()
        statusCheckID = checkID
        isCheckingStatus = true
        defer { if statusCheckID == checkID { isCheckingStatus = false } }
        let apps = registry.apps
        statuses = statuses.filter { id, _ in apps.contains(where: { $0.id == id }) }
        refreshNativeStatuses()
        let session = statusSession
        await withTaskGroup(of: (String, AppStatus).self) { group in
            for app in apps where app.manifest.launch.kind == "url" {
                if statuses[app.id] == nil { statuses[app.id] = .checking }
                group.addTask {
                    guard let url = URL(string: app.manifest.launch.value) else { return (app.id, .unreachable) }
                    return (app.id, await AppStatusProbe.webStatus(url: url, session: session))
                }
            }
            for await (id, status) in group {
                guard !Task.isCancelled, statusCheckID == checkID else { group.cancelAll(); return }
                statuses[id] = status
            }
        }
        if !Task.isCancelled, statusCheckID == checkID { lastStatusCheck = Date() }
    }
    func chooseFile() {
        let panel = NSOpenPanel(); panel.allowedContentTypes = [.json]; panel.allowsMultipleSelection = false
        panel.message = "选择应用注册文件"
        if panel.runModal() == .OK, let url = panel.url { handle(url) }
    }
    func handle(_ url: URL) {
        if url.isFileURL {
            let scoped = url.startAccessingSecurityScopedResource()
            defer { if scoped { url.stopAccessingSecurityScopedResource() } }
            do {
                let manifest = try TrayJSON.read(AppManifest.self, from: url); try manifest.validate()
                pending = PendingImport(manifest: manifest)
            } catch { problem = error.localizedDescription }
        } else if url.scheme == "tray", url.host == "manage" { NSApp.activate(ignoringOtherApps: true) }
        else {
            do {
                let route = try TrayRoute(url: url)
                if case .open(let id) = route {
                    guard let app = registry.apps.first(where: { $0.id == id }) else {
                        throw TrayError.invalid("此应用已移除，请重新添加或更新小组件。")
                    }
                    open(app.manifest)
                }
            } catch { problem = error.localizedDescription }
        }
    }
    func approveImport() {
        guard let pending else { return }
        change { registry in
            try registry.register(pending.manifest)
        }
        if problem == nil { self.pending = nil; notice = "已保存，已请求系统刷新小组件。" }
    }
    func open(_ manifest: AppManifest) {
        guard !startingApps.contains(manifest.id) else { return }
        failedLaunch = nil
        if !preview, LocalAppLauncher.supports(manifest) {
            startingApps.insert(manifest.id)
            problem = nil
            Task {
                defer { startingApps.remove(manifest.id) }
                do {
                    try await LocalAppLauncher.start(manifest)
                    guard registry.apps.contains(where: { $0.id == manifest.id && $0.manifest.launch == manifest.launch }) else { return }
                    statuses[manifest.id] = .reachable
                    requestStatusRefresh()
                    openTarget(manifest)
                } catch {
                    statuses[manifest.id] = .unreachable
                    failedLaunch = manifest
                    problem = error.localizedDescription
                }
            }
            return
        }
        openTarget(manifest)
    }
    func retryProblem() {
        guard let manifest = failedLaunch,
              registry.apps.contains(where: { $0.id == manifest.id && $0.manifest.launch == manifest.launch }) else {
            reload()
            return
        }
        open(manifest)
    }
    private func openTarget(_ manifest: AppManifest) {
        do {
            try manifest.launch.validate()
            if manifest.launch.kind == "url", let url = URL(string: manifest.launch.value) {
                guard NSWorkspace.shared.open(url) else { throw TrayError.invalid("无法打开网页入口。") }
            } else {
                guard let appURL = NSWorkspace.shared.urlForApplication(withBundleIdentifier: manifest.launch.value) else {
                    throw TrayError.invalid("未找到 \(manifest.name)，请安装应用或检查 bundle ID。")
                }
                NSWorkspace.shared.openApplication(at: appURL, configuration: NSWorkspace.OpenConfiguration()) { _, error in
                    Task { @MainActor in
                        if let error { self.problem = error.localizedDescription }
                        self.refreshNativeStatuses()
                    }
                }
            }
        } catch { problem = error.localizedDescription }
    }
}
