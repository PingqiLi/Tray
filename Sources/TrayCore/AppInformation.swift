import Foundation

/// Project lifecycle and deployment environment are intentionally independent.
public struct RepositoryInformation: Codable, Equatable, Sendable {
    public var localPath: String?
    public var webURL: String?
    public var branch: String?
    public var revision: String?
    public var workingTree: String?
    public var checkedAt: Date?
    public var problem: String?
    public init(localPath: String? = nil, webURL: String? = nil, branch: String? = nil,
                revision: String? = nil, workingTree: String? = nil, checkedAt: Date? = nil, problem: String? = nil) {
        self.localPath = localPath; self.webURL = webURL; self.branch = branch
        self.revision = revision; self.workingTree = workingTree; self.checkedAt = checkedAt; self.problem = problem
    }
    public func validate() throws {
        if let localPath {
            guard localPath.count <= 2048, localPath.hasPrefix("/") || localPath.hasPrefix("~/"),
                  !localPath.contains(where: { $0.isNewline || $0 == "\0" }) else {
                throw TrayError.invalid("仓库目录必须是本机绝对路径或 ~/ 路径。")
            }
        }
        if let webURL { try Self.validateWebURL(webURL) }
        guard localPath != nil || webURL != nil else { throw TrayError.invalid("请关联本机 Git 目录或远程仓库地址。") }
        if let workingTree, !["clean", "dirty", "unavailable"].contains(workingTree) {
            throw TrayError.invalid("Git 工作区状态无效。")
        }
        if let revision, revision.range(of: #"^[a-fA-F0-9]{7,64}$"#, options: .regularExpression) == nil {
            throw TrayError.invalid("Git 提交编号无效。")
        }
        guard (branch?.count ?? 0) <= 256, (problem?.count ?? 0) <= 200 else { throw TrayError.invalid("Git 资料过长。") }
    }
    public static func validateWebURL(_ value: String) throws {
        guard value.count <= 2048, !value.contains(where: { $0.isWhitespace }),
              let url = URL(string: value), url.scheme == "https", url.host != nil,
              url.user == nil, url.password == nil, url.query == nil, url.fragment == nil else {
            throw TrayError.invalid("仓库网页地址必须是无凭据、查询参数或片段的 HTTPS 地址。")
        }
    }
    /// Convert only recognized SSH hosting URLs; never publish credentials or local remotes.
    public static func webURL(fromRemote value: String) -> String? {
        let raw = value.trimmingCharacters(in: .whitespacesAndNewlines)
        var candidate: URLComponents?
        if raw.hasPrefix("https://") { candidate = URLComponents(string: raw) }
        else if raw.hasPrefix("ssh://"), let parts = URLComponents(string: raw),
                ["github.com", "gitlab.com", "bitbucket.org"].contains(parts.host?.lowercased() ?? "") {
            candidate = parts; candidate?.scheme = "https"; candidate?.port = nil
        } else if let match = raw.range(of: #"^(?:[^@/]+@)?(github\.com|gitlab\.com|bitbucket\.org):"#, options: .regularExpression) {
            let prefix = String(raw[match]).split(separator: "@").last!.dropLast()
            candidate = URLComponents(string: "https://\(prefix)/\(raw[match.upperBound...])")
        }
        guard var parts = candidate else { return nil }
        parts.user = nil; parts.password = nil; parts.query = nil; parts.fragment = nil
        if parts.path.hasSuffix(".git") { parts.path.removeLast(4) }
        guard let url = parts.string, (try? validateWebURL(url)) != nil else { return nil }
        return url
    }
}

public struct ProjectInformation: Codable, Equatable, Sendable {
    public var state: String
    public var repository: RepositoryInformation?
    public init(state: String = "unknown", repository: RepositoryInformation? = nil) {
        self.state = state; self.repository = repository
    }
    public static let states = ["unknown", "development", "maintenance", "paused"]
    public var stateTitle: String { ["unknown": "未标记", "development": "开发中", "maintenance": "维护中", "paused": "已暂停"][state] ?? "未标记" }
    public func validate() throws {
        guard Self.states.contains(state) else { throw TrayError.invalid("项目开发状态无效。") }
        if state == "development", repository == nil { throw TrayError.invalid("标记为开发中时，请关联 Git 仓库。") }
        try repository?.validate()
    }
}

public struct DeploymentInformation: Codable, Equatable, Identifiable, Sendable {
    public var id: String
    public var name: String
    public var mode: String
    public var environment: String
    public var host: String
    public var runtime: String
    public var launch: LaunchTarget
    public var component: String?
    public var version: String?
    public var sourceRevision: String?
    public var recordState: String?
    public var observedAt: Date?
    public var dependencies: [String]?
    public init(id: String, name: String, mode: String, environment: String = "unknown", host: String,
                runtime: String, launch: LaunchTarget, component: String? = nil, version: String? = nil, sourceRevision: String? = nil,
                recordState: String? = nil, observedAt: Date? = nil, dependencies: [String]? = nil) {
        self.id = id; self.name = name; self.mode = mode; self.environment = environment; self.host = host
        self.runtime = runtime; self.launch = launch; self.component = component; self.version = version
        self.sourceRevision = sourceRevision
        self.recordState = recordState; self.observedAt = observedAt; self.dependencies = dependencies
    }
    public var modeTitle: String { ["local": "本机", "personal": "个人设备", "public": "公开入口"][mode] ?? "未记录" }
    public var environmentTitle: String { ["unknown": "环境未标记", "development": "开发环境", "staging": "预发布环境", "production": "正式环境"][environment] ?? "环境未标记" }
    public func validate() throws {
        guard id.range(of: #"^[a-z0-9]+([.-][a-z0-9]+)*$"#, options: .regularExpression) != nil,
              !name.isEmpty, name.count <= 80, ["local", "personal", "public"].contains(mode),
              ["unknown", "development", "staging", "production"].contains(environment),
              !host.isEmpty, host.count <= 100, !runtime.isEmpty, runtime.count <= 100,
              (component?.count ?? 0) <= 100, (version?.count ?? 0) <= 100,
              (dependencies?.count ?? 0) <= 12, dependencies?.allSatisfy({ $0.count <= 200 }) ?? true else {
            throw TrayError.invalid("部署资料格式无效。")
        }
        if let recordState, !["deployed", "running", "stopped", "unknown"].contains(recordState) { throw TrayError.invalid("部署记录状态无效。") }
        if let sourceRevision, sourceRevision.range(of: #"^[a-fA-F0-9]{7,64}$"#, options: .regularExpression) == nil { throw TrayError.invalid("部署提交编号无效。") }
        try launch.validate()
    }
}

public struct AppInformation: Codable, Equatable, Sendable {
    public var schemaVersion: Int
    public var project: ProjectInformation
    public var deployments: [DeploymentInformation]
    public var collectedAt: Date?
    public init(schemaVersion: Int = 1, project: ProjectInformation = ProjectInformation(),
                deployments: [DeploymentInformation] = [], collectedAt: Date? = nil) {
        self.schemaVersion = schemaVersion; self.project = project; self.deployments = deployments; self.collectedAt = collectedAt
    }
    public func validate() throws {
        guard schemaVersion == 1, deployments.count <= 16, Set(deployments.map(\.id)).count == deployments.count else {
            throw TrayError.invalid("应用资料版本无效或部署项重复。")
        }
        try project.validate()
        for item in deployments { try item.validate() }
    }
    /// Keep owner intent, while refreshing observations from a newer catalog.
    public func mergingObservations(_ observed: AppInformation) -> AppInformation {
        guard let date = observed.collectedAt, collectedAt == nil || date > collectedAt! else { return self }
        var result = self
        for item in observed.deployments {
            if let index = result.deployments.firstIndex(where: { $0.id == item.id }) { result.deployments[index] = item }
            else { result.deployments.append(item) }
        }
        result.collectedAt = date
        if var repository = result.project.repository, let fresh = observed.project.repository {
            let sameLocal = repository.localPath.map { NSString(string: $0).expandingTildeInPath }
                == fresh.localPath.map { NSString(string: $0).expandingTildeInPath }
            let sameIdentity = repository.localPath != nil ? sameLocal : repository.webURL != nil && repository.webURL == fresh.webURL
            if sameIdentity, let checked = fresh.checkedAt, repository.checkedAt == nil || checked > repository.checkedAt! {
                repository.branch = fresh.branch; repository.revision = fresh.revision
                repository.workingTree = fresh.workingTree; repository.problem = fresh.problem; repository.checkedAt = checked
                result.project.repository = repository
            }
        }
        return result
    }
}

public struct AppInformationCatalog: Codable, Sendable {
    public var schemaVersion: Int
    public var apps: [String: AppInformation]
    public func validate() throws {
        guard schemaVersion == 1, apps.count <= 100 else { throw TrayError.invalid("应用资料目录无效。") }
        for (id, info) in apps {
            guard id.range(of: #"^[a-z0-9]+([.-][a-z0-9]+)*$"#, options: .regularExpression) != nil else { throw TrayError.invalid("资料目录的应用身份无效。") }
            try info.validate()
        }
    }
}
