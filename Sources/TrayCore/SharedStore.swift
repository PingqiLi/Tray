import Foundation

public enum SharedStore {
    public static func resolve() throws -> RegistryStore {
        #if TRAY_STANDALONE
        let support = try FileManager.default.url(for: .applicationSupportDirectory, in: .userDomainMask,
                                                 appropriateFor: nil, create: true)
        return RegistryStore(directory: support.appendingPathComponent("Tray"))
        #else
        #if TRAY_DEVELOPMENT
        if let path = Bundle.main.object(forInfoDictionaryKey: "TrayDevelopmentStore") as? String {
            return RegistryStore(directory: URL(fileURLWithPath: path))
        }
        #endif
        guard let group = Bundle.main.object(forInfoDictionaryKey: "TrayAppGroup") as? String,
              !group.isEmpty, !group.contains("$("),
              let container = FileManager.default.containerURL(forSecurityApplicationGroupIdentifier: group) else {
            throw TrayError.invalid("共享存储不可用。请在 Xcode 为 Tray 和小组件配置同一个 App Group 与签名。")
        }
        return RegistryStore(directory: container.appendingPathComponent("Library/Application Support/Tray"))
        #endif
    }
}
