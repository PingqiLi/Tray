import AppKit
import SwiftUI

@main struct TrayApplication: App {
    @StateObject private var model: TrayModel
    init() {
        _model = StateObject(wrappedValue: TrayModel(preview: CommandLine.arguments.contains("--preview")))
        if let index = CommandLine.arguments.firstIndex(of: "--render-previews"),
           CommandLine.arguments.indices.contains(index + 1) {
            PreviewRenderer.render(to: CommandLine.arguments[index + 1]); exit(0)
        }
    }
    var body: some Scene {
        Window("Tray", id: "manage") {
            ManagerView(model: model).onOpenURL { model.handle($0) }
        }.defaultSize(width: 480, height: 418)
            .windowResizability(.contentMinSize)
            .commands {
                CommandGroup(after: .newItem) {
                    Button("添加应用…") { model.chooseFile() }.keyboardShortcut("i", modifiers: .command)
                    Button("重新读取") { model.reload() }.keyboardShortcut("r", modifiers: .command)
                }
            }
    }
}

struct ManagerView: View {
    @ObservedObject var model: TrayModel
    @Environment(\.scenePhase) private var scenePhase
    @State private var removal: Registration?
    @State private var showHelp = false
    @State private var informationSelection: Registration?
    @State private var reorder: AppListReorderState?
    @State private var contentTop: CGFloat = 0
    @State private var listHeight: CGFloat = 0
    @State private var reorderCancelled = false
    @StateObject private var listScroll = AppListScrollController()
    @GestureState private var draggingHandle = false
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    init(model: TrayModel, reorderPreview: AppListReorderState? = nil) {
        self.model = model
        _reorder = State(initialValue: reorderPreview)
    }

    var body: some View {
        VStack(spacing: 0) {
            header
            if let problem = model.problem {
                HStack(alignment: .top, spacing: 8) {
                    Image(systemName: "exclamationmark.triangle")
                    Text(problem).textSelection(.enabled)
                    Spacer(minLength: 0)
                    Button("重试") { model.retryProblem() }
                }.font(.caption).padding(12)
                    .background(Color.orange.opacity(0.08), in: RoundedRectangle(cornerRadius: 10))
                    .padding(.horizontal, 20).padding(.bottom, 12)
            }
            if model.registry.apps.isEmpty {
                VStack(spacing: 12) {
                    Image(systemName: "square.stack.3d.up").font(.system(size: 28)).foregroundStyle(.secondary)
                    Text("还没有应用").font(.headline)
                    Text("添加入口，方便从这里或桌面小组件打开。")
                        .font(.callout).foregroundStyle(.secondary)
                    Button("添加已有四个应用") { model.addStarterApps() }
                        .buttonStyle(.bordered).padding(.top, 4)
                }.frame(maxWidth: .infinity, maxHeight: .infinity)
            } else {
                appList
            }
            footer
        }
        .background(Color(nsColor: .windowBackgroundColor))
        .frame(minWidth: 440, idealWidth: 480, maxWidth: .infinity,
               minHeight: 400, idealHeight: 418, maxHeight: .infinity)
        .onChange(of: draggingHandle) { _, active in
            guard !active else { return }
            // Canceled gestures have no onEnded. Allow a normal release to
            // commit first, regardless of GestureState's reset ordering.
            Task { @MainActor in
                await Task.yield()
                if !draggingHandle { cancelReorder(); reorderCancelled = false }
            }
        }
        .onChange(of: scenePhase) { _, phase in if phase != .active { cancelReorder() } }
        .onChange(of: model.registry.apps.map(\.id)) { _, _ in cancelReorder() }
        .onExitCommand { cancelReorder() }
        .task(id: reorder?.draggedID) {
            guard reorder != nil else { return }
            while !Task.isCancelled, let current = reorder {
                let delta = listScroll.scroll(by: current.scrollStep(viewportHeight: listHeight))
                if delta != 0 {
                    contentTop -= delta
                    updateReorder(pointerY: current.pointerY)
                }
                do { try await Task.sleep(for: .milliseconds(16)) } catch { return }
            }
        }
        .task(id: [String(model.statusRevision), scenePhase == .active ? "active" : "inactive"]) {
            guard scenePhase == .active, !model.preview else { return }
            while !Task.isCancelled {
                await model.refreshStatuses()
                do { try await Task.sleep(for: .seconds(20)) } catch { return }
            }
        }
        .onReceive(NSWorkspace.shared.notificationCenter.publisher(for: NSWorkspace.didLaunchApplicationNotification)) { _ in
            if !model.preview { model.refreshNativeStatuses() }
        }
        .onReceive(NSWorkspace.shared.notificationCenter.publisher(for: NSWorkspace.didTerminateApplicationNotification)) { _ in
            if !model.preview { model.refreshNativeStatuses() }
        }
            .sheet(item: $model.pending) { pending in importReview(pending) }
            .sheet(item: $informationSelection) { app in AppInformationView(model: model, app: app) }
            .alert("添加到桌面", isPresented: $showHelp) {
                Button("好", role: .cancel) {}
            } message: {
                if Bundle.main.builtInPlugInsURL.map({ FileManager.default.fileExists(atPath: $0.appendingPathComponent("TrayWidget.appex").path) }) == true {
                    Text("右键桌面，选择「编辑小组件」，搜索 Tray，选择大小并拖到桌面。小号显示 1 个应用，中号 4 个，大号 8 个。")
                } else {
                    Text("当前安装为独立管理版，可打开和管理应用。桌面小组件需要使用完整 Xcode 和签名打包后安装。")
                }
            }
            .confirmationDialog("移除 \(removal?.manifest.name ?? "应用")？", isPresented: Binding(
                get: { removal != nil }, set: { if !$0 { removal = nil } }
            ), titleVisibility: .visible) {
                Button("从 Tray 移除", role: .destructive) {
                    if let removal { model.remove(removal.id) }; removal = nil
                }
            } message: { Text("只移除入口，应用本身保留。") }
    }

    private var displayedApps: [Registration] {
        guard let reorder else { return model.registry.apps }
        let apps = Dictionary(uniqueKeysWithValues: model.registry.apps.map { ($0.id, $0) })
        return reorder.ids.compactMap { apps[$0] }
    }

    private var appList: some View {
        GeometryReader { viewport in
            ScrollView {
                ZStack(alignment: .top) {
                    ForEach(Array(displayedApps.enumerated()), id: \.element.id) { index, app in
                        let dragging = reorder?.draggedID == app.id
                        appRow(app, index: index)
                            .frame(height: AppListReorderState.rowHeight)
                            .background {
                                if dragging {
                                    RoundedRectangle(cornerRadius: 10).fill(Color(nsColor: .controlBackgroundColor))
                                        .shadow(color: .black.opacity(0.15), radius: 4, y: 2)
                                }
                            }
                            .overlay {
                                if dragging {
                                    RoundedRectangle(cornerRadius: 10).strokeBorder(Color.accentColor.opacity(0.45))
                                }
                            }
                            .overlay(alignment: .bottom) {
                                if !dragging, index < displayedApps.count - 1 {
                                    Divider().padding(.leading, 88).padding(.trailing, 12)
                                }
                            }
                            .offset(y: dragging ? (reorder?.rowTop ?? 0) : CGFloat(index) * AppListReorderState.rowStride)
                            .zIndex(dragging ? 1 : 0)
                            .animation(reduceMotion || dragging ? nil : .easeInOut(duration: 0.16), value: index)
                    }
                }
                .frame(maxWidth: .infinity)
                .frame(height: CGFloat(displayedApps.count) * AppListReorderState.rowStride, alignment: .top)
                .background(GeometryReader { content in
                    Color.clear.preference(key: AppListTopPreference.self,
                        value: content.frame(in: .named("appListViewport")).minY)
                })
                .background(AppListScrollReader(controller: listScroll).allowsHitTesting(false))
            }
            .coordinateSpace(name: "appListViewport")
            .onPreferenceChange(AppListTopPreference.self) { top in
                contentTop = top
                if let reorder { updateReorder(pointerY: reorder.pointerY) }
            }
            .onAppear { listHeight = viewport.size.height }
            .onChange(of: viewport.size.height) { _, height in
                listHeight = height
                if let reorder { updateReorder(pointerY: reorder.pointerY) }
            }
        }
        .background(Color(nsColor: .controlBackgroundColor))
        .clipShape(RoundedRectangle(cornerRadius: 12))
        .overlay(RoundedRectangle(cornerRadius: 12).strokeBorder(.separator.opacity(0.5)))
        .padding(.horizontal, 20)
    }

    private var header: some View {
        HStack(spacing: 12) {
            VStack(alignment: .leading, spacing: 4) {
                Text("我的应用").font(.system(size: 17, weight: .semibold))
                Text("\(model.registry.apps.count) 个入口 · \(model.statuses.values.filter(\.isAvailable).count) 个可用")
                    .font(.caption).foregroundStyle(.secondary)
            }
            Spacer(minLength: 8)
            Button { model.chooseFile() } label: { Label("添加", systemImage: "plus") }
                .buttonStyle(.borderedProminent).controlSize(.regular)
                .help("添加应用（⌘I）").accessibilityLabel("添加应用")
            Menu {
                Button("添加已有四个应用") { model.addStarterApps() }
                Button("重新读取") { model.reload() }
                Divider()
                Button("添加到桌面…") { showHelp = true }
            } label: {
                Image(systemName: "ellipsis").font(.system(size: 15, weight: .semibold))
                    .frame(width: 32, height: 32).contentShape(RoundedRectangle(cornerRadius: 8))
            }
            .menuStyle(.borderlessButton).menuIndicator(.hidden).fixedSize()
            .frame(width: 32, height: 32)
            .help("更多操作").accessibilityLabel("更多操作")
        }.padding(.horizontal, 20).padding(.top, 16).padding(.bottom, 16)
    }

    private func appRow(_ app: Registration, index: Int) -> some View {
        let starting = model.startingApps.contains(app.id)
        let canStart = LocalAppLauncher.supports(app.manifest)
        let needsStart = canStart && model.statuses[app.id]?.isAvailable != true
        return HStack(spacing: 8) {
            AppReorderHandle(name: app.manifest.name, active: reorder?.draggedID == app.id)
                .gesture(reorderGesture(for: app.id))
                .accessibilityAction(named: "上移") { model.move(app.id, by: -1) }
                .accessibilityAction(named: "下移") { model.move(app.id, by: 1) }
            Button { model.open(app.manifest) } label: {
                HStack(spacing: 12) {
                    TrayAppIcon(manifest: app.manifest, size: 36)
                    VStack(alignment: .leading, spacing: 4) {
                        Text(app.manifest.name).font(.system(size: 14, weight: .medium))
                            .foregroundStyle(.primary).lineLimit(1)
                        HStack(spacing: 6) {
                            Text(app.manifest.launch.kind == "bundleID" ? "原生应用" : "网页应用")
                            Text("· " + model.information(for: app).project.stateTitle)
                            if !app.visible {
                                Text("·")
                                Label("已隐藏", systemImage: "eye.slash")
                            }
                        }.font(.system(size: 11)).foregroundStyle(.secondary).lineLimit(1)
                    }
                    Spacer(minLength: 0)
                }.frame(maxWidth: .infinity, minHeight: 64).contentShape(Rectangle())
            }
            .buttonStyle(AppRowButtonStyle())
            .disabled(starting)
            .help("\(needsStart ? "启动并打开" : "打开") \(app.manifest.name)")
            .accessibilityLabel("打开 \(app.manifest.name)，项目状态：\(model.information(for: app).project.stateTitle)\(app.visible ? "" : "，已在小组件中隐藏")")
            if starting {
                HStack(spacing: 5) {
                    ProgressView().controlSize(.mini)
                    Text("启动中").font(.system(size: 11, weight: .medium))
                }.frame(width: 76, height: 26)
                    .accessibilityLabel("正在启动 \(app.manifest.name)")
            } else if needsStart {
                Button { model.open(app.manifest) } label: {
                    Label("启动", systemImage: "power")
                        .font(.system(size: 11, weight: .medium)).frame(width: 76, height: 26)
                        .foregroundStyle(Color.accentColor)
                        .background(Color.accentColor.opacity(0.09), in: Capsule())
                        .overlay(Capsule().strokeBorder(Color.accentColor.opacity(0.25)))
                }.buttonStyle(.plain)
                    .help("\(model.statuses[app.id]?.title ?? "未连接")：连接 Ray，只启动本应用已部署且停止的服务，就绪后打开")
                    .accessibilityLabel("启动并打开 \(app.manifest.name)")
            } else {
                AppStatusBadge(status: model.statuses[app.id] ?? .checking)
            }
            Button { informationSelection = app } label: {
                Image(systemName: "info.circle").frame(width: 28, height: 32)
            }.buttonStyle(.borderless).help("部署与开发资料")
                .accessibilityLabel("\(app.manifest.name) 的部署与开发资料")
            Menu { appActions(app, index: index) } label: {
                Image(systemName: "ellipsis").font(.system(size: 14, weight: .semibold))
                    .foregroundStyle(.secondary)
                    .frame(width: 32, height: 32).contentShape(RoundedRectangle(cornerRadius: 8))
            }
            .menuStyle(.borderlessButton).menuIndicator(.hidden).fixedSize()
            .frame(width: 32, height: 32)
            .help("\(app.manifest.name) 的操作").accessibilityLabel("\(app.manifest.name) 的操作")
        }
        .padding(.horizontal, 12)
        .contextMenu { appActions(app, index: index) }
    }

    private func reorderGesture(for id: String) -> some Gesture {
        DragGesture(minimumDistance: 3, coordinateSpace: .named("appListViewport"))
            .updating($draggingHandle) { _, active, _ in active = true }
            .onChanged { value in
                guard !reorderCancelled else { return }
                if reorder == nil {
                    reorder = AppListReorderState(ids: model.registry.apps.map(\.id), draggedID: id,
                        pointerY: value.startLocation.y, contentTop: contentTop)
                }
                updateReorder(pointerY: value.location.y)
            }
            .onEnded { value in
                defer { reorderCancelled = false }
                guard !reorderCancelled else { return }
                updateReorder(pointerY: value.location.y)
                guard let current = reorder else { return }
                withAnimation(reduceMotion ? nil : .easeOut(duration: 0.16)) {
                    if let destination = current.destination { model.move(current.draggedID, to: destination) }
                    reorder = nil
                }
            }
    }

    private func updateReorder(pointerY: CGFloat) {
        guard listHeight > 0 else { return }
        reorder?.update(pointerY: pointerY, contentTop: contentTop, viewportHeight: listHeight)
    }

    private func cancelReorder() {
        guard reorder != nil else { return }
        reorderCancelled = draggingHandle
        withAnimation(reduceMotion ? nil : .easeOut(duration: 0.16)) { reorder = nil }
    }

    private var footer: some View {
        HStack(spacing: 12) {
            VStack(alignment: .leading, spacing: 3) {
                Text(model.preview ? "开发预览 · 示例状态" : "拖动左侧六点排序 · 小组件按列表顺序显示")
                Group {
                    if model.preview { Text("红灯关闭 / 未连接，绿灯开启 / 可访问") }
                    else if model.isCheckingStatus { Text("正在检测入口状态…") }
                    else if let checked = model.lastStatusCheck {
                        Text("已于 \(checked.formatted(date: .omitted, time: .shortened)) 更新 · 每 20 秒检测")
                    } else { Text("窗口打开时自动检测状态") }
                }.font(.system(size: 10))
            }.font(.system(size: 11)).foregroundStyle(.secondary)
            Spacer(minLength: 0)
            Button { model.requestStatusRefresh() } label: {
                Label("刷新状态", systemImage: "arrow.clockwise")
                    .font(.system(size: 11)).fixedSize()
            }
            .buttonStyle(.borderless).disabled(model.isCheckingStatus || model.preview)
            .help("重新检测所有应用的状态")
        }.padding(.horizontal, 22).padding(.vertical, 14)
    }

    @ViewBuilder private func appActions(_ app: Registration, index: Int) -> some View {
        Button(LocalAppLauncher.supports(app.manifest) ? "启动并打开" : "打开") { model.open(app.manifest) }
            .disabled(model.startingApps.contains(app.id))
        Button("部署与开发资料…") { informationSelection = app }
        Button("上移") { model.move(app.id, by: -1) }.disabled(index == 0)
        Button("下移") { model.move(app.id, by: 1) }.disabled(index == model.registry.apps.count - 1)
        Button(app.visible ? "在小组件中隐藏" : "在小组件中显示") { model.toggle(app.id) }
        Divider()
        Button("移除…", role: .destructive) { removal = app }
    }
    private func importReview(_ pending: PendingImport) -> some View {
        VStack(alignment: .leading, spacing: 16) {
            let manifest = pending.manifest
            HStack(spacing: 12) {
                TrayAppIcon(manifest: manifest, size: 32)
                Text(manifest.name).font(.headline)
            }
            Text(manifest.launch.value).font(.callout).textSelection(.enabled)
            if let information = manifest.information {
                Text("开发状态：\(information.project.stateTitle) · \(information.deployments.count) 个部署项")
                    .font(.caption).foregroundStyle(.secondary)
                if let repository = information.project.repository {
                    Text(repository.localPath ?? repository.webURL ?? "已关联仓库").font(.caption).textSelection(.enabled)
                }
            }
            if let problem = model.problem { Text(problem).font(.caption).foregroundStyle(.red) }
            HStack {
                Spacer()
                Button("取消") { model.pending = nil }.keyboardShortcut(.cancelAction)
                Button(model.registry.apps.contains(where: { $0.id == manifest.id }) ? "更新" : "添加") {
                    model.approveImport()
                }.keyboardShortcut(.defaultAction)
            }
        }.padding(20).frame(width: 360)
    }
}

private struct AppRowButtonStyle: ButtonStyle {
    func makeBody(configuration: Configuration) -> some View {
        AppRowButton(configuration: configuration)
    }

    private struct AppRowButton: View {
        let configuration: ButtonStyleConfiguration
        @Environment(\.isFocused) private var isFocused
        @State private var hovering = false
        var body: some View {
            configuration.label
                .background(Color.primary.opacity(configuration.isPressed ? 0.08 : hovering ? 0.04 : 0),
                            in: RoundedRectangle(cornerRadius: 8))
                .overlay(RoundedRectangle(cornerRadius: 8).strokeBorder(isFocused ? Color.accentColor : .clear, lineWidth: 2))
                .onHover { hovering = $0 }
        }
    }
}

struct AppStatusBadge: View {
    let status: AppStatus
    private var color: Color {
        status == .checking ? .secondary : status.isAvailable ? Color(nsColor: .systemGreen) : Color(nsColor: .systemRed)
    }
    var body: some View {
        HStack(spacing: 6) {
            Circle().fill(color).frame(width: 7, height: 7).accessibilityHidden(true)
            Text(status.title).font(.system(size: 11, weight: .medium)).foregroundStyle(.primary)
        }
        .frame(width: 76, height: 26)
        .background(color.opacity(0.09), in: Capsule())
        .overlay(Capsule().strokeBorder(color.opacity(0.18)))
        .help(status.explanation)
        .accessibilityElement(children: .ignore)
        .accessibilityLabel("状态：\(status.title)").accessibilityHint(status.explanation)
    }
}
