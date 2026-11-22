# 应用图标的协调方案

目标是四个图标摆在 Tray 中协调，同时各自有辨识度。拾光已有完整品牌思考，作为参考；不是让所有应用改成同一个品牌。

## 取舍

- 拾光：直接复用已有的取景框、山线、日光与松石绿，SVG 与原项目文件完全一致。
- 行间：保留指南针；将外层黑色圆盘改为松绿圆角方形，暖白环线与金色指针更接近拾光的温度。
- Codex Pool：保留原来的层叠意象，去掉材质、投影和立体细节，以灰蓝底色与简单层线表达调度池。
- Guitar Daily：补上单把吉他标志，使用暖灰棕，与照片、旅行、软件工具区分。

共同点是低饱和底色、暖白主体、少量金色、相近的视觉重量；区分依靠图形和底色。无需给应用界面强行套用拾光的主题。

## 规格

| 应用 | 底色 | 图形 |
| --- | --- | --- |
| Codex Pool | `#3D5661` 灰蓝 | 三层池，底层为金色 |
| Guitar Daily | `#75654F` 暖灰棕 | 吉他，金色音孔 |
| 拾光 | `#246B60` 松石绿 | 原有取景框、山线、日光 |
| 行间 | `#34584F` 松绿 | 指南针，金色朝向 |

使用 64×64 坐标、17px 圆角，主体一般在 16–48px 内。新图形描边以 3.5px 为主，根据形状微调视觉重量；拾光原有 4px 描边保留。共同使用 `#F7F5EF` 暖白和 `#E6BF7A` 日光金。不添加渐变、投影、外圈或文字。

拾光图标直接复用其项目自有品牌矢量源文件（`shiguang-mark.svg`）。

## 文件与更新

- `assets/app-icons/source/*.svg`：可编辑矢量源文件。
- `assets/app-icons/png/`：16、32、64、128、192、512px PNG，带透明圆角。
- `assets/app-icons/preview.png`：大图、暗背景、小尺寸的并排预览。
- `Sources/TrayCore/Resources/StarterIcons/`：Tray 内使用的 128px 图标。
- `examples/*.tray.json`：已打包对应图标的注册文件。

源文件修改后，用可用的 sharp 模块生成全部产物：

```sh
# NODE_PATH 指向包含 sharp 的 node_modules，或 TRAY_SHARP_PATH 指向该模块。
NODE_PATH=/path/to/node_modules node scripts/build-icons.cjs
bash scripts/check.sh
bash scripts/build-preview.sh
build/preview/Tray.app/Contents/MacOS/Tray --render-previews build/previews
```

sharp 只用于开发时导出资源，不成为 Tray 的运行依赖。导出会更新 PNG、Swift 资源和注册示例。图标不用于表示在线、完成或其它运行状态。

这一版应用于 Tray 默认入口及接入示例。其它应用仓库、已安装的图标和已发布的网站未改动。已有注册项若想使用新版图标，重新导入同 ID 的注册示例，排序和隐藏设置会保留。没有静默替换用户自选的图标。

检查了 16px、24px 和 32px 的辨识度、原生小组件布局预览、明暗背景，以及 SVG/PNG 注册文件的实际校验。桌面系统小组件加载仍依赖完整 Xcode 与签名环境。
