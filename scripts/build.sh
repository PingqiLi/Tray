#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
if ! xcodebuild -version >/dev/null 2>&1; then
  printf '%s\n' '需要完整 Xcode。当前环境不能打包并验收系统小组件。' >&2
  exit 1
fi
if [ ! -f Config/Local.xcconfig ]; then
  printf '%s\n' '请按 README 配置 Config/Local.xcconfig 中的真实 Team ID 与 App Group。' >&2
  exit 1
fi
python3 scripts/generate-project.py --check
xcodebuild -project Tray.xcodeproj -scheme Tray -configuration Release \
  -destination 'platform=macOS' -derivedDataPath build/DerivedData build
printf '%s\n' "$PWD/build/DerivedData/Build/Products/Release/Tray.app"
