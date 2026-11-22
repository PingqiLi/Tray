#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p build/preview/Tray.app/Contents/MacOS
mkdir -p build/preview/Tray.app/Contents/Resources
cp -R Sources/TrayCore/Resources/StarterIcons build/preview/Tray.app/Contents/Resources/
cp Sources/TrayApp/Resources/Tray.icns build/preview/Tray.app/Contents/Resources/
cp Sources/TrayApp/Resources/app-information.json build/preview/Tray.app/Contents/Resources/
swiftc -swift-version 6 -parse-as-library -D TRAY_DEVELOPMENT \
  -target "$(uname -m)-apple-macosx14.0" Sources/TrayCore/*.swift \
  Sources/TrayShared/*.swift Sources/TrayApp/*.swift \
  -o build/preview/Tray.app/Contents/MacOS/Tray
python3 - <<'PY'
import plistlib
from pathlib import Path
root = Path.cwd()
with (root / 'Config/Tray-Info.plist').open('rb') as f:
    info = plistlib.load(f)
info.update(CFBundleIdentifier='local.tray.preview', CFBundleExecutable='Tray',
            TrayDevelopmentStore=str(root / 'build/preview/data'))
info.pop('TrayAppGroup', None)
# Preview must not claim the production deep-link scheme or JSON associations.
info.pop('CFBundleURLTypes', None)
info.pop('CFBundleDocumentTypes', None)
with (root / 'build/preview/Tray.app/Contents/Info.plist').open('wb') as f:
    plistlib.dump(info, f)
PY
codesign --force --sign - build/preview/Tray.app
printf '%s\n' "管理页开发预览：$PWD/build/preview/Tray.app" '此预览不包含已安装的系统小组件。'
