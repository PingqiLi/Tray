#!/usr/bin/env python3
import json
import subprocess
from pathlib import Path

root = Path(__file__).resolve().parents[1]
for path in sorted((root / 'examples').glob('*.tray.json')):
    subprocess.run([str(root / '.build/debug/trayctl'), 'validate', str(path)], check=True)
schema = json.loads((root / 'docs/app-manifest.schema.json').read_text())
assert schema['properties']['schemaVersion']['const'] == 1
assert schema['additionalProperties'] is True
print('全部接入示例已通过 Swift 实际校验。')
