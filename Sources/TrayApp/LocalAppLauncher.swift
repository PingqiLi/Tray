import Foundation

/// Imported manifests cannot supply a host, command or container name.
/// Trusted launch recovery rules are loaded solely from owner-managed local config.
@MainActor enum LocalAppLauncher {
    struct Configuration: Codable, Sendable {
        var schemaVersion: Int = 1
        var hostName: String = "远端主机"
        var connections: [[String]] = []
        var gatewayControlScript: String? = nil
        var gatewayWorkers: [String: String] = [:]
        var adapters: [AdapterRule] = []
    }

    struct AdapterRule: Codable, Sendable {
        let appId: String
        let launchURL: String
        let healthURL: String
        let containers: [String]
        let tunnelForward: String?
        let requiresJSONHealth: Bool?
    }

    struct Adapter {
        let hostName: String
        let connections: [[String]]
        let gatewayControlScript: String?
        let gatewayWorkers: [String: String]
        let healthURL: URL
        let containers: [String]
        let tunnelForward: String?
        let requiresJSONHealth: Bool
    }

    private static var cachedConfiguration: Configuration?

    static func reloadConfiguration() {
        cachedConfiguration = nil
    }

    static func configuration() -> Configuration {
        if let cached = cachedConfiguration { return cached }
        let loaded = loadConfiguration() ?? Configuration()
        cachedConfiguration = loaded
        return loaded
    }

    private static func loadConfiguration() -> Configuration? {
        var candidates: [URL] = []
        if let override = ProcessInfo.processInfo.environment["TRAY_LAUNCH_ADAPTERS"], !override.isEmpty {
            candidates.append(URL(fileURLWithPath: (override as NSString).expandingTildeInPath))
        } else {
            if let support = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask).first {
                candidates.append(support.appendingPathComponent("Tray/launch-adapters.json"))
            }
            if let bundled = Bundle.main.url(forResource: "launch-adapters", withExtension: "json") {
                candidates.append(bundled)
            }
        }
        for url in candidates where FileManager.default.fileExists(atPath: url.path) {
            guard let data = try? Data(contentsOf: url),
                  data.count <= 262_144,
                  let decoded = try? JSONDecoder().decode(Configuration.self, from: data),
                  decoded.schemaVersion == 1
            else { continue }
            return decoded
        }
        return nil
    }

    private static func isSafeIdentifier(_ value: String) -> Bool {
        !value.isEmpty && value.count <= 100 &&
        value.allSatisfy { $0.isASCII && ($0.isLetter || $0.isNumber || $0 == "-" || $0 == "_" || $0 == ".") }
    }

    private static func isSafePath(_ value: String) -> Bool {
        value.hasPrefix("/") && value.count <= 512 && !value.contains("'") && !value.contains("\n") && !value.contains("\r")
    }

    static func adapter(for manifest: AppManifest) -> Adapter? {
        guard manifest.launch.kind == "url" else { return nil }
        let config = configuration()
        guard let rule = config.adapters.first(where: { $0.appId == manifest.id && $0.launchURL == manifest.launch.value }),
              let healthURL = URL(string: rule.healthURL),
              let scheme = healthURL.scheme?.lowercased(), scheme == "http" || scheme == "https",
              !rule.containers.isEmpty,
              rule.containers.allSatisfy(isSafeIdentifier)
        else { return nil }
        let workers = config.gatewayWorkers.filter { isSafeIdentifier($0.key) && isSafeIdentifier($0.value) }
        let controlScript = config.gatewayControlScript.flatMap { isSafePath($0) ? $0 : nil }
        return Adapter(
            hostName: config.hostName.isEmpty ? "远端主机" : config.hostName,
            connections: config.connections,
            gatewayControlScript: controlScript,
            gatewayWorkers: workers,
            healthURL: healthURL,
            containers: rule.containers,
            tunnelForward: rule.tunnelForward,
            requiresJSONHealth: rule.requiresJSONHealth ?? false
        )
    }

    static func supports(_ manifest: AppManifest) -> Bool { adapter(for: manifest) != nil }

    static let sshOptions = ["-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes",
                             "-o", "ConnectTimeout=5", "-o", "ConnectionAttempts=1",
                             "-o", "ServerAliveInterval=20", "-o", "ServerAliveCountMax=3"]

    static func recoveryCommand(for adapter: Adapter) -> String {
        let names = adapter.containers.map { "\"\($0)\"" }.joined(separator: ",")
        let workersLiteral = adapter.gatewayWorkers
            .sorted { $0.key < $1.key }
            .map { "\"\($0.key)\":\"\($0.value)\"" }
            .joined(separator: ",")
        let controlPath = adapter.gatewayControlScript ?? ""
        let script = """
        import json,subprocess,sys
        workers={\(workersLiteral)}
        control="\(controlPath)"
        for name in [\(names)]:
            result=subprocess.run(["docker","inspect","--format","{{json .State}}",name],capture_output=True,text=True)
            if result.returncode:
                if name not in workers or not control:
                    sys.exit("尚未部署已登记服务："+name+"。请先使用该应用的部署流程安装。")
                result=subprocess.run(["python3",control,"ensure","--app",workers[name]],capture_output=True,text=True,timeout=25)
                if result.returncode:
                    sys.exit("本应用入口未就绪；请检查入口进程或公共访问层，未重启其他应用。")
                continue
            state=json.loads(result.stdout)
            if state.get("Running") and not state.get("Paused"):
                continue
            if state.get("Status") not in ["exited","created"]:
                sys.exit("服务状态异常："+name+"。未执行重启。")
            result=subprocess.run(["docker","start",name],capture_output=True,text=True,timeout=20)
            if result.returncode:
                sys.exit("无法启动服务："+name+"。请检查该应用日志。")
        """
        return "python3 -c '" + script + "'"
    }

    static func start(_ manifest: AppManifest) async throws {
        guard let adapter = adapter(for: manifest) else { throw TrayError.invalid("此入口没有配置服务启动方式。") }
        guard !adapter.connections.isEmpty else { throw TrayError.invalid("尚未配置 \(adapter.hostName) 的 SSH 连接方式。") }
        try await ensureReady(healthURL: adapter.healthURL, name: manifest.name,
                              requiresJSONHealth: adapter.requiresJSONHealth) {
            // No restart, build/pull, Serve mutation or other app operations.
            var lastFailure = ""
            for connection in adapter.connections {
                try Task.checkCancellation()
                do {
                    try await run(executable: "/usr/bin/ssh",
                                  arguments: sshOptions + connection + [recoveryCommand(for: adapter)],
                                  timeout: 30, name: manifest.name)
                    if let forward = adapter.tunnelForward, !forward.isEmpty {
                        try await run(executable: "/usr/bin/ssh", arguments: ["-fNT"] + sshOptions + [
                            "-o", "ExitOnForwardFailure=yes", "-L", forward
                        ] + connection, timeout: 10, name: manifest.name)
                    }
                    return
                } catch is CancellationError { throw CancellationError() }
                catch { lastFailure = error.localizedDescription }
            }
            throw TrayError.invalid("\(manifest.name) 无法连接 \(adapter.hostName)，已尝试已配置的 SSH 连接。请确认主机在线。\(lastFailure)")
        }
    }

    static func ensureReady(healthURL: URL, attempts: Int = 12,
                            delay: Duration = .milliseconds(400), name: String = "应用",
                            requiresJSONHealth: Bool = true,
                            start: () async throws -> Void) async throws {
        let configuration = AppStatusProbe.makeSession().configuration
        configuration.timeoutIntervalForRequest = 1
        configuration.timeoutIntervalForResource = 1
        let session = URLSession(configuration: configuration)
        defer { session.invalidateAndCancel() }
        if await isHealthy(healthURL, session: session, requiresJSON: requiresJSONHealth) { return }
        try Task.checkCancellation()
        try await start()
        for _ in 0..<attempts {
            try Task.checkCancellation()
            if await isHealthy(healthURL, session: session, requiresJSON: requiresJSONHealth) { return }
            try await Task.sleep(for: delay)
        }
        throw TrayError.invalid("\(name) 的启动操作已完成，但入口仍不可访问。请检查主机网络连接及该应用健康状态；可重试。")
    }

    private static func isHealthy(_ url: URL, session: URLSession, requiresJSON: Bool) async -> Bool {
        if !requiresJSON { return await AppStatusProbe.webStatus(url: url, session: session) == .reachable }
        do {
            let (data, response) = try await session.data(from: url)
            guard let response = response as? HTTPURLResponse,
                  response.statusCode == 200, response.url == url,
                  data.count <= 4096,
                  let body = try JSONSerialization.jsonObject(with: data) as? [String: Any]
            else { return false }
            return body["ok"] as? Bool == true
        } catch { return false }
    }

    static func run(executable: String, arguments: [String], timeout: TimeInterval, name: String = "应用") async throws {
        let process = Process()
        process.executableURL = URL(fileURLWithPath: executable)
        process.arguments = arguments
        var environment = ProcessInfo.processInfo.environment
        environment["SHELL"] = "/bin/zsh"
        process.environment = environment
        process.standardInput = FileHandle.nullDevice
        process.standardOutput = FileHandle.nullDevice
        let errors = Pipe()
        process.standardError = errors
        do { try process.run() }
        catch { throw TrayError.invalid("无法执行 \(name) 的启动操作：\(error.localizedDescription)") }
        defer { if process.isRunning { process.terminate() } }
        let deadline = ContinuousClock.now + .milliseconds(Int64(timeout * 1000))
        while process.isRunning {
            try Task.checkCancellation()
            guard ContinuousClock.now < deadline else {
                throw TrayError.invalid("\(name) 启动超时，请检查主机网络和 SSH。")
            }
            try await Task.sleep(for: .milliseconds(100))
        }
        guard process.terminationStatus == 0 else {
            let data = errors.fileHandleForReading.readDataToEndOfFile()
            let detail = String(decoding: data.suffix(600), as: UTF8.self).trimmingCharacters(in: .whitespacesAndNewlines)
            throw TrayError.invalid("\(name) 启动失败。\(detail)")
        }
    }
}
