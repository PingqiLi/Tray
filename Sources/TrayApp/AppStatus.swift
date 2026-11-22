import AppKit
import Foundation

enum AppStatus: Equatable, Sendable {
    case checking, running, stopped, notInstalled, reachable, unreachable, serviceError

    var title: String {
        switch self {
        case .checking: return "检测中"
        case .running: return "已开启"
        case .stopped: return "已关闭"
        case .notInstalled: return "未安装"
        case .reachable: return "可访问"
        case .unreachable: return "未连接"
        case .serviceError: return "服务异常"
        }
    }

    var isAvailable: Bool { self == .running || self == .reachable }

    var explanation: String {
        switch self {
        case .checking: return "正在检测入口状态。"
        case .running: return "应用正在本机运行。"
        case .stopped: return "应用已安装，目前没有运行。点击应用可打开。"
        case .notInstalled: return "本机未找到此应用，请先安装或检查入口设置。"
        case .reachable: return "网页入口可以连接；需要登录的页面仍需在浏览器中登录。"
        case .unreachable: return "无法连接网页入口，请检查网络或对应服务。"
        case .serviceError: return "网页入口返回错误，请检查对应服务。"
        }
    }
}

enum AppStatusProbe {
    @MainActor static func nativeStatus(bundleID: String) -> AppStatus {
        if NSRunningApplication.runningApplications(withBundleIdentifier: bundleID).contains(where: { !$0.isTerminated }) {
            return .running
        }
        return NSWorkspace.shared.urlForApplication(withBundleIdentifier: bundleID) == nil ? .notInstalled : .stopped
    }

    static func makeSession() -> URLSession {
        let configuration = URLSessionConfiguration.ephemeral
        configuration.timeoutIntervalForRequest = 5
        configuration.timeoutIntervalForResource = 8
        configuration.httpCookieStorage = nil
        configuration.urlCredentialStorage = nil
        configuration.urlCache = nil
        return URLSession(configuration: configuration)
    }

    static func webStatus(url: URL, session: URLSession) async -> AppStatus {
        do {
            var request = URLRequest(url: url, cachePolicy: .reloadIgnoringLocalCacheData, timeoutInterval: 5)
            request.httpMethod = "HEAD"
            var code = try await responseCode(request, session: session)
            // Some static hosts do not implement HEAD. Read only the GET headers.
            if code == 405 || code == 501 {
                try Task.checkCancellation()
                request.httpMethod = "GET"
                code = try await responseCode(request, session: session)
            }
            try Task.checkCancellation()
            guard let code else { return .unreachable }
            // An authentication gate still means the service is available.
            return (200..<400).contains(code) || code == 401 || code == 403 ? .reachable : .serviceError
        } catch { return .unreachable }
    }

    private static func responseCode(_ request: URLRequest, session: URLSession) async throws -> Int? {
        let (bytes, response) = try await session.bytes(for: request)
        defer { bytes.task.cancel() }
        return (response as? HTTPURLResponse)?.statusCode
    }
}
