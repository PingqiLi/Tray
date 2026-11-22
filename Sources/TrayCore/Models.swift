import Foundation

public enum TrayError: LocalizedError {
    case invalid(String)
    public var errorDescription: String? {
        switch self { case .invalid(let reason): return reason }
    }
}

public struct LaunchTarget: Codable, Equatable, Sendable {
    public let kind: String
    public let value: String
    public init(kind: String, value: String) { self.kind = kind; self.value = value }

    public func validate() throws {
        switch kind {
        case "url":
            guard let url = URL(string: value),
                  ["http", "https"].contains(url.scheme?.lowercased() ?? ""),
                  url.host != nil, url.user == nil, url.password == nil else {
                throw TrayError.invalid("网页入口必须是无内嵌账号密码的 HTTP 或 HTTPS 地址。")
            }
        case "bundleID":
            guard value.range(of: #"^[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)+$"#, options: .regularExpression) != nil else {
                throw TrayError.invalid("原生应用需要有效的 bundle ID。")
            }
        default: throw TrayError.invalid("不支持的打开方式：\(kind)。v1 支持 url 和 bundleID。")
        }
    }
}

public struct AppManifest: Codable, Equatable, Identifiable, Sendable {
    public let schemaVersion: Int
    public let id: String
    public let name: String
    public let subtitle: String?
    public let symbol: String?
    public let tint: String?
    public let iconPNG: Data?
    public let launch: LaunchTarget
    public var information: AppInformation?
    public init(schemaVersion: Int = 1, id: String, name: String, subtitle: String? = nil,
                symbol: String? = nil, tint: String? = nil, iconPNG: Data? = nil, launch: LaunchTarget,
                information: AppInformation? = nil) {
        self.schemaVersion = schemaVersion; self.id = id; self.name = name
        self.subtitle = subtitle; self.symbol = symbol; self.tint = tint; self.launch = launch
        self.iconPNG = iconPNG
        self.information = information
    }
    public func validate() throws {
        guard schemaVersion == 1 else { throw TrayError.invalid("注册协议版本 \(schemaVersion) 暂不支持。") }
        guard id.range(of: #"^[a-z0-9]+([.-][a-z0-9]+)*$"#, options: .regularExpression) != nil,
              id.count <= 100 else { throw TrayError.invalid("应用 ID 使用小写字母、数字、点或连字符，最多 100 字符。") }
        guard !name.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty,
              name.count <= 40 else { throw TrayError.invalid("应用名称不能为空，最多 40 字符。") }
        guard (subtitle?.count ?? 0) <= 100, (symbol?.count ?? 0) <= 100 else {
            throw TrayError.invalid("简介或图标名称过长。")
        }
        if let tint, tint.range(of: #"^#[0-9A-Fa-f]{6}$"#, options: .regularExpression) == nil {
            throw TrayError.invalid("颜色使用 #RRGGBB 格式。")
        }
        if let iconPNG { try TrayIconData.validate(iconPNG) }
        try launch.validate()
        try information?.validate()
    }
    public var widgetURL: URL { URL(string: "tray://open/\(id)")! }
}

public struct Registration: Codable, Equatable, Identifiable, Sendable {
    public var manifest: AppManifest
    public var visible: Bool = true
    public var id: String { manifest.id }
    public init(manifest: AppManifest, visible: Bool = true) {
        self.manifest = manifest; self.visible = visible
    }
    public func caption() -> String {
        return manifest.subtitle ?? "打开应用"
    }
}

public struct Registry: Codable, Equatable, Sendable {
    public var schemaVersion: Int = 1
    public var apps: [Registration] = []
    public init(apps: [Registration] = []) { self.apps = apps }
    public var visibleApps: [Registration] { apps.filter(\.visible) }
    /// Destination is a gap in the current list, from zero through apps.count.
    public mutating func move(_ id: String, to destination: Int) {
        guard let source = apps.firstIndex(where: { $0.id == id }),
              (0...apps.count).contains(destination) else { return }
        let app = apps.remove(at: source)
        apps.insert(app, at: destination > source ? destination - 1 : destination)
    }
    public mutating func register(_ manifest: AppManifest) throws {
        try manifest.validate()
        if let index = apps.firstIndex(where: { $0.id == manifest.id }) {
            var updated = manifest
            // Re-importing an older v1 entrance must not erase owner-maintained project information.
            if updated.information == nil { updated.information = apps[index].manifest.information }
            apps[index].manifest = updated
        } else { apps.append(Registration(manifest: manifest)) }
    }
    public func validate() throws {
        guard schemaVersion == 1, Set(apps.map(\.id)).count == apps.count else {
            throw TrayError.invalid("注册表版本不支持或存在重复 ID。")
        }
        for app in apps {
            try app.manifest.validate()
        }
    }
}

public enum TrayJSON {
    public static func decoder() -> JSONDecoder {
        let decoder = JSONDecoder(); decoder.dateDecodingStrategy = .iso8601; return decoder
    }
    public static func encoder() -> JSONEncoder {
        let encoder = JSONEncoder(); encoder.dateEncodingStrategy = .iso8601
        encoder.outputFormatting = [.prettyPrinted, .sortedKeys, .withoutEscapingSlashes]; return encoder
    }
    public static func read<T: Decodable>(_ type: T.Type, from url: URL, maximumBytes: Int = 262_144) throws -> T {
        let attributes = try FileManager.default.attributesOfItem(atPath: url.path)
        guard ((attributes[.size] as? NSNumber)?.intValue ?? Int.max) <= maximumBytes else {
            throw TrayError.invalid("文件超过允许的大小（\(maximumBytes / 1024) KiB）。")
        }
        return try decoder().decode(type, from: Data(contentsOf: url))
    }
}

public enum TrayRoute: Equatable {
    case open(String)
    public init(url: URL) throws {
        guard url.scheme == "tray", url.host == "open", url.query == nil, url.fragment == nil,
              url.pathComponents.count == 2 else { throw TrayError.invalid("无法识别的 Tray 链接。") }
        self = .open(url.lastPathComponent)
    }
}
