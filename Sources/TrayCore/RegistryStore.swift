import Foundation

public struct RegistryStore: Sendable {
    public let directory: URL
    public var file: URL { directory.appendingPathComponent("registry.json") }
    public init(directory: URL) { self.directory = directory }
    public func load() throws -> Registry {
        guard FileManager.default.fileExists(atPath: file.path) else { return Registry() }
        let registry = try TrayJSON.read(Registry.self, from: file, maximumBytes: 16_777_216)
        try registry.validate(); return registry
    }
    public func save(_ registry: Registry) throws {
        try registry.validate()
        let data = try TrayJSON.encoder().encode(registry)
        guard data.count <= 16_777_216 else { throw TrayError.invalid("注册表已超过 16 MiB，请缩小图标或减少条目。") }
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        // The containing app is the only writer. Atomic replacement keeps the widget's reads consistent.
        try data.write(to: file, options: .atomic)
    }
}
