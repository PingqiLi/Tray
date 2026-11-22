import Foundation

public enum StarterApps {
    private static func icon(_ name: String) -> Data? {
        #if SWIFT_PACKAGE
        let bundle = Bundle.module
        #else
        let bundle = Bundle.main
        #endif
        guard let url = bundle.url(forResource: name, withExtension: "png", subdirectory: "StarterIcons") else { return nil }
        return try? Data(contentsOf: url)
    }
    public static let manifests: [AppManifest] = [
        AppManifest(id: "local.codex-pool", name: "Codex Pool", subtitle: "订阅与额度", symbol: "cpu", tint: "#3D5661",
                    iconPNG: icon("codex-pool"),
                    launch: LaunchTarget(kind: "bundleID", value: "local.codex.pool-menu")),
        AppManifest(id: "local.guitar-daily", name: "Guitar Daily", subtitle: "每日练习", symbol: "guitars", tint: "#75654F",
                    iconPNG: icon("guitar-daily"),
                    launch: LaunchTarget(kind: "url", value: "http://127.0.0.1:8787/")),
        AppManifest(id: "local.shiguang", name: "拾光", subtitle: "照片与后期", symbol: "photo.on.rectangle", tint: "#246B60",
                    iconPNG: icon("shiguang"),
                    launch: LaunchTarget(kind: "url", value: "http://127.0.0.1:7860/")),
        AppManifest(id: "local.waylines", name: "行间", subtitle: "旅行与手帐", symbol: "map", tint: "#34584F",
                    iconPNG: icon("waylines"),
                    launch: LaunchTarget(kind: "url", value: "https://server.tail.ts.net:8445/"))
    ]
}
