# Tray 视觉标识

Tray 是个人应用的托盘。采用确认的 B 方案：银灰底板、白色小托盘和三张微微错开的彩色应用卡片，表达收纳、归拢和随手打开。图标使用轻微渐变、高光与阴影呈现层次；独立标识简化为同一意象的单色剪影。卡片颜色不代表应用的在线或选中状态。

## 色彩与文字

| 用途 | 色值 |
| --- | --- |
| 单色深色标识，蓝灰 | `#455D6B` |
| 单色浅色标识，暖白 | `#F7F5EF` |
| 底板，银灰渐变 | `#E7ECEE` → `#C6D1D8` |
| 托盘，白色渐变 | `#FFFFFF` → `#E4E8EB` |
| 左侧卡片，雾蓝 | `#8FB4C8` → `#4D819F` |
| 中央卡片，杏橙 | `#EAB38F` → `#CC8865` |
| 右侧卡片，鼠尾草绿 | `#B4C5AC` → `#7A9A78` |

品牌名称保持 `Tray`，使用系统无衬线字体，中等或半粗字重。对外说明可用「个人应用，随手打开」。管理页继续使用原生系统背景、文字色和列表；品牌色用于图标与独立标识，不给每个应用入口染色。

## 资源

- `assets/brand/tray-icon.svg`：1024px app icon 的可编辑矢量源，透明边缘、内缩圆角底板。
- `assets/brand/tray-icon-1024.png`：高清 PNG。
- `assets/brand/Tray.iconset/`：macOS 16、32、128、256、512 点及各自的 2 倍图。
- `Sources/TrayApp/Resources/Tray.icns`：正式应用与开发预览共用的 macOS 图标。
- `assets/brand/tray-mark.svg`：透明背景的单色深色标识。
- `assets/brand/tray-mark-light.svg`：深背景使用的暖白标识。
- `assets/brand/preview.png`：图标、标识、色卡与 16–128px 尺寸预览。

独立标识保持比例，四周至少保留一张卡片宽度的空白。浅背景用深色版，深背景用暖白版。不增加外圈、文字或运行状态角标。App icon 的圆角和透明边缘已包含在资源中，避免再次裁切。

## 生成与接入

```sh
NODE_PATH=/path/to/node_modules node scripts/build-brand.cjs
python3 scripts/generate-project.py
bash scripts/build-preview.sh
```

`sharp` 只用于开发时生成 PNG，macOS 自带 `iconutil` 生成 ICNS，不增加应用运行依赖。导出脚本只更新 Tray 自身的品牌资源。

`Config/Tray-Info.plist` 的 `CFBundleIconFile` 指向 `Tray`；工程生成器将 `Tray.icns` 放进主应用资源，开发预览脚本也复制同一个文件。修改源文件后应重新导出和构建。完整 Xcode 的正式签名构建仍须在相应环境中验收。
