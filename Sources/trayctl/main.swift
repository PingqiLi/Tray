import Foundation
import TrayCore

let usage = """
trayctl validate <app.tray.json>
trayctl register <app.tray.json>
trayctl example
trayctl inspect-repository <local-directory>
trayctl validate-information <app-information.json>
trayctl attach-icon <app.tray.json> <icon.png | icon.icns> <output.tray.json>

register 将文件交给 Tray 原生应用，确认入口后保存并请求刷新小组件。
"""

do {
    let args = Array(CommandLine.arguments.dropFirst())
    if args.count == 4, args[0] == "attach-icon" {
        let app = try TrayJSON.read(AppManifest.self, from: URL(fileURLWithPath: args[1]))
        let icon = try TrayIconData.prepare(from: URL(fileURLWithPath: args[2]))
        let updated = AppManifest(schemaVersion: app.schemaVersion, id: app.id, name: app.name,
            subtitle: app.subtitle, symbol: app.symbol, tint: app.tint, iconPNG: icon, launch: app.launch, information: app.information)
        try updated.validate()
        try TrayJSON.encoder().encode(updated).write(to: URL(fileURLWithPath: args[3]), options: .atomic)
        print("已加入原图标：\(args[3])")
    } else if args.count == 2, args[0] == "validate-information" {
        let catalog = try TrayJSON.read(AppInformationCatalog.self, from: URL(fileURLWithPath: args[1]), maximumBytes: 1_048_576)
        try catalog.validate()
        print("应用资料目录有效：\(catalog.apps.count) 项")
    } else if args.count == 2, args[0] == "inspect-repository" {
        let information = RepositoryProbe.inspect(path: args[1])
        print(String(decoding: try TrayJSON.encoder().encode(information), as: UTF8.self))
    } else if args == ["example"] {
        print(String(decoding: try TrayJSON.encoder().encode(StarterApps.manifests[0]), as: UTF8.self))
    } else {
        guard args.count == 2, ["validate", "register"].contains(args[0]) else {
            throw TrayError.invalid(usage)
        }
        let url = URL(fileURLWithPath: args[1]).standardizedFileURL
        try TrayJSON.read(AppManifest.self, from: url).validate()
        if args[0] == "validate" { print("有效：\(url.lastPathComponent)") }
        else {
            let process = Process(); process.executableURL = URL(fileURLWithPath: "/usr/bin/open")
            process.arguments = ["-b", "local.tray", url.path]
            try process.run(); process.waitUntilExit()
            guard process.terminationStatus == 0 else { throw TrayError.invalid("请先安装或打开 Tray.app。") }
            print("已交给 Tray 审核：\(url.lastPathComponent)")
        }
    }
} catch {
    FileHandle.standardError.write(Data("\(error.localizedDescription)\n".utf8)); exit(1)
}
