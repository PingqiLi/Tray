// swift-tools-version: 6.0
import PackageDescription

let package = Package(
    name: "Tray", platforms: [.macOS(.v14)],
    products: [.library(name: "TrayCore", targets: ["TrayCore"]),
               .executable(name: "trayctl", targets: ["trayctl"])],
    targets: [.target(name: "TrayCore", resources: [.copy("Resources/StarterIcons")]),
              .executableTarget(name: "trayctl", dependencies: ["TrayCore"]),
              .executableTarget(name: "TrayCoreChecks", dependencies: ["TrayCore"], path: "Tests/TrayCoreTests")]
)
