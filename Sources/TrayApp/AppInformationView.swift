import AppKit
import SwiftUI

struct AppInformationView: View {
    @ObservedObject var model: TrayModel
    let app: Registration
    @Environment(\.dismiss) private var dismiss
    @State private var draft = AppInformation()
    @State private var projectState = "unknown"
    @State private var repositoryPath = ""
    @State private var repositoryURL = ""
    @State private var inspection: RepositoryInformation?
    @State private var inspecting = false
    @State private var feedback: String?
    @State private var chosenURL: URL?
    @State private var inspectionID = UUID()

    @MainActor init(model: TrayModel, app: Registration) {
        self.model = model; self.app = app
        let info = model.information(for: app)
        _draft = State(initialValue: info)
        _projectState = State(initialValue: info.project.state)
        _repositoryPath = State(initialValue: info.project.repository?.localPath ?? "")
        _repositoryURL = State(initialValue: info.project.repository?.webURL ?? "")
        _inspection = State(initialValue: info.project.repository)
    }

    var body: some View {
        VStack(spacing: 0) {
            HStack(spacing: 12) {
                TrayAppIcon(manifest: app.manifest, size: 36)
                VStack(alignment: .leading, spacing: 3) {
                    Text(app.manifest.name).font(.headline)
                    Text("部署与开发资料").font(.caption).foregroundStyle(.secondary)
                }
                Spacer()
                Button("完成") { dismiss() }.keyboardShortcut(.cancelAction)
            }.padding(20)
            Divider()
            ScrollView {
                VStack(alignment: .leading, spacing: 22) {
                    projectSection
                    repositorySection
                    deploymentSection
                }.padding(20).frame(maxWidth: .infinity, alignment: .leading)
            }
            Divider()
            HStack {
                Text(feedback ?? "开发状态由你标记，不随 Git 本地修改自动改变。")
                    .font(.caption).foregroundStyle(feedback == nil ? Color.secondary : .orange)
                Spacer(minLength: 8)
                Button("保存开发资料") { save() }.buttonStyle(.borderedProminent).disabled(inspecting)
            }.padding(16)
        }
        .background(Color(nsColor: .windowBackgroundColor))
        .frame(minWidth: 500, idealWidth: 560, minHeight: 480, idealHeight: 660)
        .onAppear {
            draft = model.information(for: app); projectState = draft.project.state
            repositoryPath = draft.project.repository?.localPath ?? ""
            repositoryURL = draft.project.repository?.webURL ?? ""
            inspection = draft.project.repository
        }
        .onDisappear { inspectionID = UUID(); chosenURL?.stopAccessingSecurityScopedResource() }
    }

    private var projectSection: some View {
        VStack(alignment: .leading, spacing: 10) {
            Text("项目开发状态").font(.headline)
            Picker("状态", selection: $projectState) {
                ForEach(ProjectInformation.states, id: \.self) { state in
                    Text(ProjectInformation(state: state).stateTitle).tag(state)
                }
            }.pickerStyle(.segmented)
            Text("项目可以正在开发，同时保持正式版本运行。标记开发中时需要关联 Git 仓库。")
                .font(.caption).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
        }
    }

    private var repositorySection: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack {
                Text("Git 仓库").font(.headline)
                Spacer()
                Button(inspecting ? "读取中…" : "读取 Git 状态") { inspect() }
                    .disabled(repositoryPath.isEmpty || inspecting || model.preview)
            }
            HStack {
                VStack(alignment: .leading, spacing: 3) {
                    Text("本机目录").font(.caption).foregroundStyle(.secondary)
                    Text(repositoryPath.isEmpty ? "尚未关联" : repositoryPath).font(.callout).textSelection(.enabled)
                        .lineLimit(2).truncationMode(.middle)
                }
                Spacer()
                Button("选择仓库…") { chooseRepository() }
                if !repositoryPath.isEmpty {
                    Button("打开目录") { NSWorkspace.shared.open(URL(fileURLWithPath: NSString(string: repositoryPath).expandingTildeInPath)) }
                }
            }
            if !repositoryPath.isEmpty || !repositoryURL.isEmpty {
                Button("解除仓库关联") { repositoryPath = ""; repositoryURL = ""; inspection = nil }
                    .font(.caption).disabled(inspecting)
            }
            TextField("远程仓库 HTTPS 地址（可选）", text: $repositoryURL)
                .textFieldStyle(.roundedBorder).accessibilityLabel("远程 Git 仓库地址")
            if let url = URL(string: repositoryURL), (try? RepositoryInformation.validateWebURL(repositoryURL)) != nil {
                Link("打开远程仓库", destination: url).font(.callout)
            }
            if let inspection {
                VStack(alignment: .leading, spacing: 6) {
                    informationRow("分支", inspection.branch ?? (inspection.revision == nil ? "未读取" : "游离 HEAD"))
                    informationRow("提交", inspection.revision.map { String($0.prefix(12)) } ?? "未记录")
                    informationRow("本地修改", ["clean": "无未提交修改", "dirty": "有未提交修改", "unavailable": "暂不可读取"][inspection.workingTree ?? ""] ?? "未读取")
                    if let date = inspection.checkedAt { Text("Git 快照：" + date.formatted()).font(.caption).foregroundStyle(.secondary) }
                    if let problem = inspection.problem { Text(problem).font(.caption).foregroundStyle(.orange) }
                }
            }
            Text("这里读取本机工作区，不代表线上部署的提交。读取不会拉取、提交或切换分支。")
                .font(.caption).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
        }
    }

    private var deploymentSection: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text("部署视图").font(.headline)
            if draft.deployments.isEmpty {
                Text("尚未登记部署资料；当前只知道应用入口。").font(.callout).foregroundStyle(.secondary)
                Text(app.manifest.launch.value).font(.caption).textSelection(.enabled)
            }
            ForEach(draft.deployments) { item in
                VStack(alignment: .leading, spacing: 10) {
                    HStack(alignment: .top) {
                        Text(item.name).font(.subheadline.weight(.semibold))
                        Spacer()
                        Text(item.environmentTitle).font(.caption).foregroundStyle(.secondary)
                    }
                    HStack(spacing: 8) {
                        Label(item.modeTitle, systemImage: "laptopcomputer.and.iphone")
                        Image(systemName: "arrow.right").accessibilityHidden(true)
                        Label(item.host, systemImage: "server.rack")
                    }.font(.callout)
                    informationRow("运行方式", item.runtime)
                    informationRow(item.component ?? "版本", item.version ?? "未记录")
                    informationRow("部署提交", item.sourceRevision.map { String($0.prefix(12)) } ?? "未记录")
                    informationRow("部署记录", ["deployed": "已部署", "running": "进程运行中", "stopped": "进程已停止", "unknown": "未核实"][item.recordState ?? "unknown"] ?? "未核实")
                    if item.launch == app.manifest.launch {
                        informationRow("当前入口", (model.statuses[app.id] ?? .checking).title)
                    }
                    Text(item.launch.value).font(.caption).textSelection(.enabled).fixedSize(horizontal: false, vertical: true)
                    Button("打开此入口") {
                        model.open(AppManifest(id: app.id, name: app.manifest.name, launch: item.launch))
                    }.buttonStyle(.link)
                    if let dependencies = item.dependencies {
                        Text(dependencies.joined(separator: " · ")).font(.caption).foregroundStyle(.secondary)
                    }
                    if let date = item.observedAt { Text("部署资料核对：" + date.formatted()).font(.caption).foregroundStyle(.secondary) }
                }
                .padding(14).frame(maxWidth: .infinity, alignment: .leading)
                .background(Color(nsColor: .controlBackgroundColor), in: RoundedRectangle(cornerRadius: 10))
            }
            Text("部署资料是采集快照；入口灯只表示连通性。没有记录的线上提交不会用本机 HEAD 代替。")
                .font(.caption).foregroundStyle(.secondary).fixedSize(horizontal: false, vertical: true)
        }
    }

    private func informationRow(_ title: String, _ value: String) -> some View {
        HStack(alignment: .top, spacing: 12) {
            Text(title).foregroundStyle(.secondary).frame(width: 76, alignment: .leading)
            Text(value).textSelection(.enabled).frame(maxWidth: .infinity, alignment: .leading)
        }.font(.caption)
    }

    private func chooseRepository() {
        let panel = NSOpenPanel(); panel.canChooseFiles = false; panel.canChooseDirectories = true
        panel.allowsMultipleSelection = false; panel.message = "选择此应用的 Git 工作区"
        guard panel.runModal() == .OK, let url = panel.url else { return }
        chosenURL?.stopAccessingSecurityScopedResource(); chosenURL = url
        _ = url.startAccessingSecurityScopedResource()
        repositoryPath = url.path; repositoryURL = ""; inspection = nil; inspect()
    }

    private func inspect() {
        guard !model.preview, !repositoryPath.isEmpty else { return }
        let path = repositoryPath; let id = UUID(); inspectionID = id; inspecting = true; feedback = nil
        Task {
            let result = await Task.detached(priority: .utility) { RepositoryProbe.inspect(path: path) }.value
            guard id == inspectionID else { return }
            inspection = result; inspecting = false
            if result.workingTree != "unavailable" {
                repositoryPath = result.localPath ?? path
                if repositoryURL.isEmpty { repositoryURL = result.webURL ?? "" }
            }
        }
    }

    private func save() {
        var information = draft
        information.project.state = projectState
        let path = repositoryPath.trimmingCharacters(in: .whitespacesAndNewlines)
        let url = repositoryURL.trimmingCharacters(in: .whitespacesAndNewlines)
        if !path.isEmpty, path != draft.project.repository?.localPath, inspection?.workingTree == "unavailable" {
            feedback = "所选目录不是可读取的 Git 工作区。请重新选择，或解除本机关联后仅填写远程仓库地址。"
            return
        }
        if path.isEmpty && url.isEmpty { information.project.repository = nil }
        else {
            var repository = inspection ?? RepositoryInformation()
            repository.localPath = path.isEmpty ? nil : path
            repository.webURL = url.isEmpty ? nil : url
            information.project.repository = repository
        }
        if model.saveInformation(information, for: app.id) { draft = information; feedback = "开发资料已保存到此 Mac；门户资料需重新采集发布后更新。" }
        else { feedback = model.problem }
    }
}
