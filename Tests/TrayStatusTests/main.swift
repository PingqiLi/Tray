import AppKit
import Foundation

@main struct StatusChecks {
    static func main() async throws {
        let base = URL(string: CommandLine.arguments[1])!
        let configuration = AppStatusProbe.makeSession().configuration
        if CommandLine.arguments.count > 2 {
            // Route the bundled ATS check only to the local fixture, even though
            // its URL uses the registered tailnet IP. No real app is contacted.
            configuration.connectionProxyDictionary = [
                "HTTPEnable": 1, "HTTPProxy": "127.0.0.1",
                "HTTPPort": Int(CommandLine.arguments[2])!,
                "ExceptionsList": [String](), "ExcludeSimpleHostnames": 0
            ]
        }
        let session = URLSession(configuration: configuration)
        defer { session.invalidateAndCancel() }
        if CommandLine.arguments.contains("--expect-ats-blocked") {
            let result = await AppStatusProbe.webStatus(url: base.appendingPathComponent("ok"), session: session)
            guard result == .unreachable else { fatalError("The old app policy must block the HTTP IP") }
            print("已复现旧打包配置的 HTTP IP 拦截。")
            return
        }
        let cases: [(String, AppStatus)] = [
            ("ok", .reachable), ("auth", .reachable), ("forbidden", .reachable),
            ("head-not-allowed", .reachable), ("head-not-implemented", .reachable),
            ("missing", .serviceError), ("server-error", .serviceError),
            ("fallback-missing", .serviceError), ("disconnect", .unreachable),
            ("large", .reachable), ("redirect", .reachable)
        ]
        for (path, expected) in cases {
            let result = await AppStatusProbe.webStatus(url: base.appendingPathComponent(path), session: session)
            guard result == expected else { fatalError("\(path): expected \(expected), got \(result)") }
        }
        let task = Task { await AppStatusProbe.webStatus(url: base.appendingPathComponent("slow"), session: session) }
        try await Task.sleep(for: .milliseconds(50))
        let start = Date()
        task.cancel()
        _ = await task.value
        guard Date().timeIntervalSince(start) < 1 else { fatalError("Cancellation did not stop the request") }
        let shortConfiguration = configuration.copy() as! URLSessionConfiguration
        shortConfiguration.timeoutIntervalForResource = 0.15
        let shortSession = URLSession(configuration: shortConfiguration)
        let timedOut = await AppStatusProbe.webStatus(url: base.appendingPathComponent("slow"), session: shortSession)
        shortSession.invalidateAndCancel()
        guard timedOut == .unreachable else { fatalError("Timeout must be unavailable") }
        let missing = AppStatusProbe.nativeStatus(bundleID: "invalid.tray.status-fixture")
        guard missing == .notInstalled else { fatalError("Missing native application must be unavailable") }
        print("状态检查通过：HTTP、登录页、HEAD 回退、重定向、连接失败、超时、取消与未安装应用。")
    }
}
