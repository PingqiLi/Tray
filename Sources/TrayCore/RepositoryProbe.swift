import Foundation
import Darwin

/// Read-only Git inspection. Never fetch, run hooks, refresh credentials or write the index.
public enum RepositoryProbe {
    public static func inspect(path: String) -> RepositoryInformation {
        var result = RepositoryInformation(localPath: path, workingTree: "unavailable", checkedAt: Date())
        do {
            try result.validate()
            let root = try run(path, ["rev-parse", "--show-toplevel"])
            guard root.code == 0, !root.text.isEmpty else { throw TrayError.invalid("此目录不是可读取的 Git 工作区。") }
            result.localPath = root.text
            let branch = try run(path, ["symbolic-ref", "--quiet", "--short", "HEAD"])
            if branch.code == 0 { result.branch = branch.text }
            let head = try run(path, ["rev-parse", "--verify", "HEAD"])
            if head.code == 0 { result.revision = head.text }
            let remote = try run(path, ["remote", "get-url", "origin"])
            if remote.code == 0 { result.webURL = RepositoryInformation.webURL(fromRemote: remote.text) }
            let status = try run(path, ["status", "--porcelain=v1", "--untracked-files=normal"])
            guard status.code == 0 || status.truncated else { throw TrayError.invalid("无法读取 Git 工作区状态。") }
            result.workingTree = status.text.isEmpty ? "clean" : "dirty"
            try result.validate()
        } catch {
            result.workingTree = "unavailable"
            result.branch = nil; result.revision = nil; result.webURL = nil
            // Never surface command output: a remote URL or path could contain secrets.
            result.problem = "仓库暂不可读取；请检查目录、访问权限与 Git 安装。"
        }
        return result
    }

    private struct Output { let code: Int32; let text: String; let truncated: Bool }
    private static func run(_ path: String, _ args: [String]) throws -> Output {
        let scratch = FileManager.default.temporaryDirectory.appendingPathComponent("tray-git-" + UUID().uuidString)
        try FileManager.default.createDirectory(at: scratch, withIntermediateDirectories: false, attributes: [.posixPermissions: 0o700])
        defer { try? FileManager.default.removeItem(at: scratch) }
        let output = scratch.appendingPathComponent("output")
        FileManager.default.createFile(atPath: output.path, contents: nil, attributes: [.posixPermissions: 0o600])
        let handle = try FileHandle(forWritingTo: output)
        defer { try? handle.close() }
        let process = Process()
        process.executableURL = URL(fileURLWithPath: "/usr/bin/git")
        process.arguments = ["--no-optional-locks", "-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null",
                             "-c", "core.quotepath=true", "-C", NSString(string: path).expandingTildeInPath] + args
        var environment = ProcessInfo.processInfo.environment
        for name in ["GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_CONFIG_COUNT", "GIT_CONFIG_PARAMETERS", "GIT_ALTERNATE_OBJECT_DIRECTORIES"] { environment.removeValue(forKey: name) }
        environment["GIT_OPTIONAL_LOCKS"] = "0"; environment["GIT_TERMINAL_PROMPT"] = "0"
        environment["LC_ALL"] = "C"
        process.environment = environment
        process.standardOutput = handle; process.standardError = FileHandle.nullDevice
        try process.run()
        let deadline = ProcessInfo.processInfo.systemUptime + 2
        var truncated = false
        while process.isRunning {
            let size = (try? FileManager.default.attributesOfItem(atPath: output.path)[.size] as? NSNumber)?.intValue ?? 0
            truncated = size > 65_536
            if truncated || ProcessInfo.processInfo.systemUptime >= deadline {
                process.terminate()
                let grace = ProcessInfo.processInfo.systemUptime + 0.2
                while process.isRunning && ProcessInfo.processInfo.systemUptime < grace { usleep(10_000) }
                if process.isRunning { kill(process.processIdentifier, SIGKILL) }
                break
            }
            usleep(10_000)
        }
        process.waitUntilExit()
        if ProcessInfo.processInfo.systemUptime >= deadline && !truncated { throw TrayError.invalid("Git 读取超时。") }
        let reader = try FileHandle(forReadingFrom: output)
        defer { try? reader.close() }
        let bytes = try reader.read(upToCount: 65_536) ?? Data()
        return Output(code: process.terminationStatus,
                      text: String(decoding: bytes, as: UTF8.self).trimmingCharacters(in: .whitespacesAndNewlines), truncated: truncated)
    }
}
