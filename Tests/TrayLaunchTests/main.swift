import Foundation

@main struct LaunchChecks {
    @MainActor static func main() async throws {
        if CommandLine.arguments.count == 3, CommandLine.arguments[1] == "--recovery-command" {
            guard let manifest = StarterApps.manifests.first(where: { $0.id == CommandLine.arguments[2] }),
                  let adapter = LocalAppLauncher.adapter(for: manifest) else { fatalError("Unknown app") }
            print(LocalAppLauncher.recoveryCommand(for: adapter))
            return
        }
        let base = URL(string: CommandLine.arguments[1])!
        let guitar = StarterApps.manifests[1]
        guard LocalAppLauncher.supports(guitar),
              !LocalAppLauncher.supports(AppManifest(id: guitar.id, name: guitar.name,
                    launch: LaunchTarget(kind: "url", value: "https://example.invalid/"))),
              !LocalAppLauncher.supports(AppManifest(id: "local.other", name: guitar.name, launch: guitar.launch))
        else { fatalError("Only a trusted app/entrance pair may start SSH") }
        for manifest in StarterApps.manifests.dropFirst() {
            guard LocalAppLauncher.supports(manifest),
                  !LocalAppLauncher.supports(AppManifest(id: manifest.id, name: "Renamed",
                    launch: LaunchTarget(kind: "url", value: "https://example.invalid/")))
            else { fatalError("All three Ray apps need a bounded, trusted start adapter") }
        }

        var starts = 0
        try await LocalAppLauncher.ensureReady(healthURL: base.appendingPathComponent("ready")) { starts += 1 }
        guard starts == 0 else { fatalError("An already healthy app must not start a duplicate connection") }
        try await LocalAppLauncher.ensureReady(healthURL: base.appendingPathComponent("pending")) {
            starts += 1
            _ = try await URLSession.shared.data(from: base.appendingPathComponent("activate"))
        }
        guard starts == 1 else { fatalError("A disconnected app must start exactly once") }
        try await LocalAppLauncher.ensureReady(healthURL: base.appendingPathComponent("auth"),
                                              requiresJSONHealth: false) { fatalError("A login gate is already available") }

        for path in ["unready", "wrong-body", "wrong-type", "redirect", "error"] {
            var rejected = false
            do {
                try await LocalAppLauncher.ensureReady(healthURL: base.appendingPathComponent(path),
                    attempts: 2, delay: .zero) {}
            } catch { rejected = true }
            guard rejected else { fatalError("Must not open browser for \(path)") }
        }
        try await LocalAppLauncher.run(executable: "/usr/bin/true", arguments: [], timeout: 1)
        var failed = false
        do { try await LocalAppLauncher.run(executable: "/usr/bin/false", arguments: [], timeout: 1) }
        catch { failed = true }
        guard failed else { fatalError("Nonzero startup must fail") }
        let start = ContinuousClock.now
        do {
            try await LocalAppLauncher.run(executable: "/bin/sleep", arguments: ["5"], timeout: 0.15)
            fatalError("Hung startup must time out")
        } catch {}
        guard ContinuousClock.now - start < .seconds(2) else { fatalError("Startup blocked the UI") }
        let task = Task { try await LocalAppLauncher.run(executable: "/bin/sleep", arguments: ["5"], timeout: 10) }
        try await Task.sleep(for: .milliseconds(100))
        task.cancel()
        do { try await task.value; fatalError("Canceled startup must stop") } catch {}
        print("启动检查通过：固定入口、已就绪复用、先启动后检测、健康验证、失败、超时与取消。")
    }
}
