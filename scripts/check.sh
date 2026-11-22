#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
swift run TrayCoreChecks
swift build --product trayctl
python3 scripts/generate-project.py --check
python3 scripts/check-examples.py
mkdir -p build/check
core=(Sources/TrayCore/*.swift)
shared=(Sources/TrayShared/*.swift)
app=(Sources/TrayApp/*.swift)
widget=(Sources/TrayWidget/*.swift)
swiftc -swift-version 6 -parse-as-library -target "$(uname -m)-apple-macosx14.0" \
  -D TRAY_DEVELOPMENT "${core[@]}" "${shared[@]}" "${app[@]}" -o build/check/Tray
swiftc -swift-version 6 -parse-as-library -application-extension -target "$(uname -m)-apple-macosx14.0" \
  "${core[@]}" "${shared[@]}" "${widget[@]}" -o build/check/TrayWidget
swiftc -swift-version 6 -parse-as-library -target "$(uname -m)-apple-macosx14.0" \
  Sources/TrayApp/AppStatus.swift Tests/TrayStatusTests/main.swift -o build/check/TrayStatusChecks
python3 Tests/check-status.py
swiftc -swift-version 6 -parse-as-library -target "$(uname -m)-apple-macosx14.0" \
  "${core[@]}" Sources/TrayApp/AppStatus.swift Sources/TrayApp/LocalAppLauncher.swift \
  Tests/TrayLaunchTests/main.swift -o build/check/TrayLaunchChecks
python3 Tests/check-launch.py
swiftc -swift-version 6 -parse-as-library -target "$(uname -m)-apple-macosx14.0" \
  "${core[@]}" Sources/TrayApp/AppReordering.swift Tests/TrayReorderTests/main.swift \
  -o build/check/TrayReorderChecks
build/check/TrayReorderChecks
printf '%s\n' 'Core 测试、接入示例、工程一致性、App 和 Widget 扩展编译通过。'
