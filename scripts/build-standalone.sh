#!/bin/bash
# Installable manager for Macs without full Xcode. Does not include WidgetKit.
set -euo pipefail
cd "$(dirname "$0")/.."
bundle=build/standalone/Tray.app
mkdir -p "$bundle/Contents/MacOS" "$bundle/Contents/Resources"
cp -R Sources/TrayCore/Resources/StarterIcons "$bundle/Contents/Resources/"
cp Sources/TrayApp/Resources/Tray.icns "$bundle/Contents/Resources/"
catalog=build/app-information/native.json
if [ ! -f "$catalog" ]; then catalog=Sources/TrayApp/Resources/app-information.json; fi
cp "$catalog" "$bundle/Contents/Resources/app-information.json"
if [ -f "local/launch-adapters.json" ]; then
  cp "local/launch-adapters.json" "$bundle/Contents/Resources/launch-adapters.json"
else
  rm -f "$bundle/Contents/Resources/launch-adapters.json"
fi
swiftc -swift-version 6 -parse-as-library -O -D TRAY_STANDALONE \
  -target "$(uname -m)-apple-macosx14.0" Sources/TrayCore/*.swift \
  Sources/TrayShared/*.swift Sources/TrayApp/*.swift -o "$bundle/Contents/MacOS/Tray"
python3 - <<'PY'
import json
import plistlib
from pathlib import Path
with Path('Config/Tray-Info.plist').open('rb') as f:
    info = plistlib.load(f)
info.update(CFBundleIdentifier='local.tray', CFBundleExecutable='Tray',
            CFBundleShortVersionString='0.3.2', CFBundleVersion='5')
info.pop('TrayAppGroup', None)
ats_file = Path('local/ats-exceptions.json')
if ats_file.is_file():
    domains = json.loads(ats_file.read_text()).get('insecureHTTPDomains', [])
    if domains:
        ats = info.setdefault('NSAppTransportSecurity', {'NSAllowsLocalNetworking': True})
        exceptions = ats.setdefault('NSExceptionDomains', {})
        for domain in domains:
            exceptions[domain] = {'NSExceptionAllowsInsecureHTTPLoads': True}
with Path('build/standalone/Tray.app/Contents/Info.plist').open('wb') as f:
    plistlib.dump(info, f)
PY
codesign --force --sign - "$bundle"
printf '%s\n' "独立管理版：$PWD/${bundle}（不含系统小组件）"
