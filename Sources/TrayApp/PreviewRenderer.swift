import AppKit
import SwiftUI

@MainActor enum PreviewRenderer {
    static func render(to path: String) {
        do {
            let directory = URL(fileURLWithPath: path)
            try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
            let apps = StarterApps.manifests.map { Registration(manifest: $0) }
            for (name, width, height, capacity) in [("small", 170.0, 170.0, 1), ("medium", 340.0, 170.0, 4), ("large", 340.0, 354.0, 8)] {
                for scheme in [ColorScheme.light, .dark] {
                    let view = TrayWidgetContent(apps: apps, capacity: capacity)
                        .padding(16).frame(width: width, height: height)
                        .background(scheme == .light ? Color.white : Color(nsColor: .windowBackgroundColor))
                        .environment(\.colorScheme, scheme)
                    let renderer = ImageRenderer(content: view); renderer.scale = 2
                    guard let cgImage = renderer.cgImage else { throw TrayError.invalid("预览渲染失败。") }
                    let bitmap = NSBitmapImageRep(cgImage: cgImage)
                    guard let data = bitmap.representation(using: .png, properties: [:]) else { throw TrayError.invalid("PNG 生成失败。") }
                    try data.write(to: directory.appendingPathComponent("\(name)-\(scheme == .light ? "light" : "dark").png"))
                }
            }
            for scheme in [ColorScheme.light, .dark] {
                let informationModel = TrayModel(preview: true)
                let informationView = AppInformationView(model: informationModel, app: informationModel.registry.apps[0])
                    .frame(width: 560, height: 660).environment(\.colorScheme, scheme)
                let informationHost = NSHostingView(rootView: informationView)
                informationHost.frame = NSRect(x: 0, y: 0, width: 560, height: 660)
                informationHost.appearance = NSAppearance(named: scheme == .light ? .aqua : .darkAqua)
                informationHost.layoutSubtreeIfNeeded()
                if let bitmap = informationHost.bitmapImageRepForCachingDisplay(in: informationHost.bounds) {
                    informationHost.cacheDisplay(in: informationHost.bounds, to: bitmap)
                    if let data = bitmap.representation(using: .png, properties: [:]) {
                        try data.write(to: directory.appendingPathComponent("information-\(scheme == .light ? "light" : "dark").png"))
                    }
                }
                for width in [440.0, 480.0] {
                    let model = TrayModel(preview: true)
                    var dragging = AppListReorderState(ids: model.registry.apps.map(\.id),
                        draggedID: model.registry.apps[0].id, pointerY: 32, contentTop: 0)!
                    dragging.update(pointerY: 132, contentTop: 0, viewportHeight: 290)
                    for (suffix, state) in [("", nil), ("-drag", Optional(dragging))] {
                        let view = ManagerView(model: model, reorderPreview: state).frame(width: width, height: 418)
                            .environment(\.colorScheme, scheme)
                        let hosting = NSHostingView(rootView: view)
                        hosting.frame = NSRect(x: 0, y: 0, width: width, height: 418)
                        hosting.appearance = NSAppearance(named: scheme == .light ? .aqua : .darkAqua)
                        hosting.layoutSubtreeIfNeeded()
                        guard let bitmap = hosting.bitmapImageRepForCachingDisplay(in: hosting.bounds) else {
                            throw TrayError.invalid("管理页预览渲染失败。")
                        }
                        hosting.cacheDisplay(in: hosting.bounds, to: bitmap)
                        guard let data = bitmap.representation(using: .png, properties: [:]) else {
                            throw TrayError.invalid("管理页 PNG 生成失败。")
                        }
                        try data.write(to: directory.appendingPathComponent("manager-\(Int(width))-\(scheme == .light ? "light" : "dark")\(suffix).png"))
                    }
                }
            }
            print("预览已写入 \(path)")
        } catch { FileHandle.standardError.write(Data("\(error.localizedDescription)\n".utf8)); exit(1) }
    }
}
