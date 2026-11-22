import Foundation
import TrayCore

// Standalone checks also run with Command Line Tools, which does not ship XCTest/Testing.
func expect(_ condition: @autoclosure () throws -> Bool, _ message: String) throws {
    if try !condition() { throw TrayError.invalid("验证失败：\(message)") }
}
func rejects(_ message: String, _ action: () throws -> Void) throws {
    do { try action() } catch { return }
    throw TrayError.invalid("验证失败：\(message) 应被拒绝")
}
func manifest(_ id: String = "local.test", url: String = "https://example.com/") -> AppManifest {
    AppManifest(id: id, name: "测试应用", launch: LaunchTarget(kind: "url", value: url))
}
func check(_ name: String, _ action: () throws -> Void) throws { try action(); print("通过：\(name)") }

do {
    try check("拖动到任意位置，保留隐藏偏好并持久化") {
        let a = Registration(manifest: manifest("local.a"))
        let b = Registration(manifest: manifest("local.b"), visible: false)
        let c = Registration(manifest: manifest("local.c"))
        var registry = Registry(apps: [a, b, c])
        registry.move("local.a", to: 3)
        try expect(registry.apps == [b, c, a], "首行拖到末尾")
        registry.move("local.a", to: 0)
        try expect(registry.apps == [a, b, c], "末行拖到首位")
        registry.move("local.c", to: 1)
        try expect(registry.apps == [a, c, b], "跨过中间行")
        let unchanged = registry
        registry.move("local.c", to: 2)
        registry.move("local.missing", to: 0)
        registry.move("local.a", to: -1)
        registry.move("local.a", to: 4)
        try expect(registry == unchanged, "原位与非法目标不改变顺序")
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: directory) }
        let store = RegistryStore(directory: directory)
        try store.save(registry)
        try expect(store.load() == registry, "重开后保留排序和隐藏偏好")
        try expect(registry.visibleApps == [a, c], "小组件遵循新顺序")
    }
    try check("重复注册保留顺序与隐藏偏好") {
        var registry = Registry()
        try registry.register(manifest()); try registry.register(manifest("local.second"))
        registry.apps[0].visible = false
        try registry.register(manifest(url: "https://example.com/new"))
        try expect(registry.apps.map(\.id) == ["local.test", "local.second"], "顺序")
        try expect(!registry.apps[0].visible, "隐藏偏好")
        try expect(registry.visibleApps.count == 1, "显示列表")
        try expect(registry.apps[0].manifest.launch.value == "https://example.com/new", "入口更新")
    }
    try check("拒绝危险入口、错误版本和非法 ID") {
        for url in ["file:///etc/passwd", "javascript:alert(1)", "tray://open/local.test", "https://user:secret@example.com", "https://"] {
            try rejects(url) { try manifest(url: url).validate() }
        }
        try rejects("未知协议版本") {
            try AppManifest(schemaVersion: 2, id: "test", name: "test", launch: LaunchTarget(kind: "url", value: "https://example.com")).validate()
        }
        try rejects("目录穿越 ID") { try manifest("../../outside").validate() }
        try rejects("空白名称") {
            try AppManifest(id: "test", name: "  ", launch: LaunchTarget(kind: "url", value: "https://example.com")).validate()
        }
    }
    try check("原子存储往返、空注册表和损坏保护") {
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: directory) }
        let store = RegistryStore(directory: directory)
        try expect(store.load().apps.isEmpty, "新注册表为空")
        var registry = Registry(); try registry.register(manifest())
        try store.save(registry); try expect(store.load() == registry, "持久化往返")
        try store.save(Registry()); try expect(store.load().apps.isEmpty, "全部移除后不重置")
        try Data("broken json".utf8).write(to: store.file)
        try rejects("损坏注册表") { _ = try store.load() }
        try expect(String(contentsOf: store.file, encoding: .utf8) == "broken json", "不覆盖损坏原文件")
    }
    try check("重复 ID 与文件大小限制") {
        let app = Registration(manifest: manifest())
        try rejects("重复 ID") { try Registry(apps: [app, app]).validate() }
        let file = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: file) }
        try Data(repeating: 32, count: 262_145).write(to: file)
        try rejects("超大文件") { _ = try TrayJSON.read(AppManifest.self, from: file) }
    }
    try check("小组件链接只按已注册 ID 打开") {
        try expect(TrayRoute(url: URL(string: "tray://open/local.test")!) == .open("local.test"), "应用路由")
        for link in ["tray://open/local.test?url=https://evil.test", "tray://open/a/b", "https://open/local.test"] {
            try rejects(link) { _ = try TrayRoute(url: URL(string: link)!) }
        }
    }
    try check("兼容额外字段，校验四个现有入口") {
        let data = Data(#"{"schemaVersion":1,"id":"test","name":"Test","launch":{"kind":"url","value":"https://example.com"},"futureField":true}"#.utf8)
        try TrayJSON.decoder().decode(AppManifest.self, from: data).validate()
        for app in StarterApps.manifests { try app.validate() }
    }
    try check("四个图标随注册文件离线保存，拒绝损坏图标") {
        try expect(StarterApps.manifests.filter { $0.iconPNG != nil }.count == 4, "四个应用图标")
        for app in StarterApps.manifests where app.iconPNG != nil {
            let data = try TrayJSON.encoder().encode(app)
            let decoded = try TrayJSON.decoder().decode(AppManifest.self, from: data)
            try expect(decoded.iconPNG == app.iconPNG, "图标往返")
        }
        try rejects("非法图片") { try TrayIconData.validate(Data("not png".utf8)) }
        try rejects("超大图片") { try TrayIconData.validate(Data(repeating: 0, count: 65_537)) }
    }
    try check("开发状态与部署环境独立，开发中必须关联仓库") {
        try rejects("开发中缺少仓库") { try ProjectInformation(state: "development").validate() }
        let repo = RepositoryInformation(localPath: "~/Projects/example", workingTree: "dirty")
        let deployment = DeploymentInformation(id: "personal", name: "个人网页", mode: "personal", environment: "production", host: "Ray", runtime: "独立网关", launch: manifest().launch)
        let info = AppInformation(project: ProjectInformation(state: "development", repository: repo), deployments: [deployment])
        try info.validate()
        try expect(info.project.state == "development" && info.deployments[0].environment == "production", "开发中可以保留正式部署")
        try ProjectInformation(state: "maintenance", repository: repo).validate()
        for url in ["javascript:alert(1)", "http://github.com/a/b", "https://token@github.com/a/b", "https://github.com/a/b?token=secret"] {
            try rejects("不安全仓库地址") { try RepositoryInformation(webURL: url).validate() }
        }
    }
    try check("旧注册更新不抹去开发资料，资料可持久化") {
        var app = manifest()
        app.information = AppInformation(project: ProjectInformation(state: "development", repository: RepositoryInformation(webURL: "https://example.invalid/owner/project")))
        var registry = Registry(); try registry.register(app)
        try registry.register(manifest(url: "https://example.com/updated"))
        try expect(registry.apps[0].manifest.information == app.information, "旧文件更新保留资料")
        let data = try TrayJSON.encoder().encode(registry)
        try expect(TrayJSON.decoder().decode(Registry.self, from: data) == registry, "开发资料往返")
    }
    try check("Git 只读探测、无远程访问且不暴露凭据") {
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: directory) }
        func git(_ args: [String]) throws {
            let process = Process(); process.executableURL = URL(fileURLWithPath: "/usr/bin/git")
            process.arguments = ["-C", directory.path, "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null"] + args
            process.standardOutput = FileHandle.nullDevice; process.standardError = FileHandle.nullDevice
            try process.run(); process.waitUntilExit()
            try expect(process.terminationStatus == 0, "临时 Git 夹具")
        }
        try expect(RepositoryProbe.inspect(path: directory.path).workingTree == "unavailable", "普通目录不冒充Git")
        try git(["init", "-q"])
        try git(["-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid", "commit", "--allow-empty", "-qm", "fixture"])
        try git(["remote", "add", "origin", "https://dummy-token@example.invalid/team/project.git"])
        let index = directory.appendingPathComponent(".git/index")
        let before = try? Data(contentsOf: index)
        let snapshot = RepositoryProbe.inspect(path: directory.path)
        try expect(snapshot.workingTree == "clean", "干净工作区")
        try expect(snapshot.webURL == "https://example.invalid/team/project", "移除远程凭据")
        try expect(!String(decoding: TrayJSON.encoder().encode(snapshot), as: UTF8.self).contains("dummy-token"), "无凭据回传")
        try expect((try? Data(contentsOf: index)) == before, "不改Git索引")
        try Data("fixture".utf8).write(to: directory.appendingPathComponent("untracked.txt"))
        try expect(RepositoryProbe.inspect(path: directory.path).workingTree == "dirty", "识别未跟踪修改")
        try expect(RepositoryInformation.webURL(fromRemote: "git@github.com:owner/repo.git") == "https://github.com/owner/repo", "识别SSH仓库网页")
        try expect(RepositoryInformation.webURL(fromRemote: "/private/local/repository") == nil, "本机远程路径不公开")
    }
    try check("更新部署快照保留所有者的开发状态与仓库关联") {
        let old = Date(timeIntervalSince1970: 100), fresh = Date(timeIntervalSince1970: 200)
        let local = DeploymentInformation(id: "local", name: "本机", mode: "local", host: "Mac", runtime: "原生", launch: manifest().launch)
        var observedDeployment = DeploymentInformation(id: "personal", name: "个人", mode: "personal", host: "Ray", runtime: "网关", launch: manifest().launch, version: "old")
        let saved = AppInformation(project: ProjectInformation(state: "development", repository: RepositoryInformation(localPath: "~/Projects/fixture", branch: "old", checkedAt: old)), deployments: [local, observedDeployment], collectedAt: old)
        observedDeployment.version = "new"
        let observed = AppInformation(project: ProjectInformation(repository: RepositoryInformation(localPath: "~/Projects/fixture", branch: "new", checkedAt: fresh)), deployments: [observedDeployment], collectedAt: fresh)
        let result = saved.mergingObservations(observed)
        try expect(result.project.state == "development", "开发状态保持")
        try expect(result.deployments.count == 2 && result.deployments[1].version == "new", "更新记录保留额外实例")
        try expect(result.project.repository?.branch == "new", "同仓库的新Git观察")
        try expect(result.mergingObservations(saved) == result, "旧快照不回退新资料")
    }
    print("12 组协议与持久化验证通过。")
} catch {
    FileHandle.standardError.write(Data("\(error.localizedDescription)\n".utf8)); exit(1)
}
