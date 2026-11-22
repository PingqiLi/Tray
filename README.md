# Tray

macOS 原生小组件中的个人应用入口。把自己做的 App 放在一起，方便打开和管理。

Tray 管理入口：添加、排序、隐藏和移除应用。Guitar Daily 支持按需建立本机连接，确认服务就绪后打开；各应用的数据、版本更新和任务仍由自身管理。

现在也提供应用的部署与开发资料：Mac 的资料按钮、网页卡片的展开详情及按主机分组的部署视图。项目开发状态、部署环境与 Git 本地修改分别记录；开发中需要关联本机或远程 Git 仓库。见 [应用资料协议](docs/app-information-protocol.md)。

后续扩展规划见 [开发工作台路线图](docs/roadmap.md)：从 Git 源码基线、项目总览、Codex 会话关联，逐步推进到需求管理、交付追踪与邮箱入口。路线图明确区分现有能力和待实现阶段。

## 首版

- 原生 WidgetKit 小组件，支持小、中、大三种大小，分别显示前 1、4、8 个可见应用。
- SwiftUI 管理页：导入注册文件、更新入口、按住图标左侧的六点手柄上下拖动排序、隐藏或移除；拖动行固定在列表内并实时换位，松开后保存；也保留菜单中的上移／下移。
- Guitar Daily、拾光、行间未连接时均可点击「启动」；只恢复本应用已部署且停止的服务，Guitar Daily 同时建立本机 SSH 通道。启动中显示进度并防止重复启动，失败后的「重试」会重新执行该应用启动。
- 网页应用使用 HTTP/HTTPS 地址，原生应用使用 bundle ID。
- 管理页提供独立的操作菜单和红绿状态灯；小组件只显示应用自己的图标和名称。
- 原生应用按本机进程显示「已开启／已关闭／未安装」；网页按入口连通性显示「可访问／未连接／服务异常」。窗口处于前台时每 20 秒自动检测，也可手动刷新。
- Tray 自身使用托盘与应用卡片标识，包含 macOS app icon 和明暗单色版本，见 [视觉标识](docs/brand.md)。
- 四个默认入口的图标已协调尺寸、留白与色彩，拾光保留原品牌，见 [图标方案](docs/app-icons.md)。
- 同一 ID 再次导入会更新应用资料，保留排序和显示偏好。
- 提供 Codex Pool、Guitar Daily、拾光、行间的注册示例；在管理页可以一次添加这四个应用。

## 开发与检查

需要 macOS 14+、Swift 6。无第三方运行依赖。

```sh
bash scripts/check.sh
```

检查包括 12 组协议与持久化验证、四个真实接入示例、状态、启动流程和拖动边界验证、Xcode 工程一致性，以及应用和 WidgetKit 扩展的独立编译。验证程序用 Swift 标准库编写，不依赖仅随完整 Xcode 提供的 XCTest / Swift Testing。

只查看管理页和小组件布局：

```sh
bash scripts/build-preview.sh
open build/preview/Tray.app --args --preview
# 导出小组件三种大小，以及管理页 440/480 宽度的明暗外观：
build/preview/Tray.app/Contents/MacOS/Tray --render-previews build/previews
```

**开发预览不包含已安装的系统小组件。** `--preview` 使用内存数据；预览 App 的导入和保存使用 `build/preview/data`，与正式 App Group 隔离。预览也不注册正式 `tray://` 链接。

`--preview` 和导出的管理页图片使用明确标注的示例状态，不访问真实入口。直接运行开发 App（不加 `--preview`）即可检测实际状态。网页检测优先请求 HEAD，不支持时改用 GET，只读取响应头；不携带浏览器登录信息。登录门槛（401/403）视为服务可连接，其他 HTTP 错误显示「服务异常」。灯号不代表网页在浏览器中打开与否，也不代表登录后的所有功能正常。

## 安装原生小组件

1. 安装完整 Xcode，打开 `Tray.xcodeproj`。
2. 把 `Config/Local.xcconfig.example` 复制为 `Config/Local.xcconfig`，填写真实的 `DEVELOPMENT_TEAM`。本地文件已忽略。
3. 在 Tray 与 TrayWidget 两个 target 的 Signing & Capabilities 中确认签名和同一个 App Group。默认使用 macOS 的 `<TEAM_ID>.local.tray` 命名。按 Xcode 和账号实际支持情况配置，不使用临时签名模拟共享容器。
4. 选择 Tray scheme 构建运行；打开管理页，添加已有四个应用或导入注册文件。
5. 右键桌面，选择「编辑小组件」，搜索 Tray，选择大小并拖到桌面。

也可在已配置完整 Xcode 和签名后执行 `bash scripts/build.sh`，产物位于 `build/DerivedData/Build/Products/Release/Tray.app`，包含 `TrayWidget.appex`。首次运行后确认小组件列表中能找到 Tray，再做桌面点击验收。

当前开发机器仅有 Command Line Tools，未安装完整 Xcode，且无有效签名身份。编译和导出的视图预览不能证明系统已加载小组件；桌面添加、沙盒共享、重启后保留和实际点击仍待完整 Xcode 环境验收。

没有完整 Xcode 时可构建独立管理版：`bash scripts/build-standalone.sh`，产物为 `build/standalone/Tray.app`。本机已安装到 `/Applications/Tray.app`，注册表保存在 `~/Library/Application Support/Tray/registry.json`，支持真实状态检测和 `tray://` 链接。此版本不包含系统小组件。

## 接入新应用

完整分级接入入口、声明文件与 Schema 总表、可复制脚本对照表及 AI agent 指令模板见 **[Tray 应用接入总指南](docs/integration-guide.md)**：

- **L1（最小入口注册）**：仅需 `app.tray.json` 与 `trayctl validate/register`，见 [注册协议 v1](docs/registration-protocol.md)。
- **L2（完整开发契约）**：补齐品牌色卡与圆角图标规范、`release/` 与 `storage/` 隔离、`tray-project.json` 与 `scripts/tray-contract.py`，见 [应用开发协议 v1](docs/app-development-protocol.md)。
- **L3（多端门户、统一导航与隔离更新）**：补齐 `tray-deployment.json`、`tray-navigation.json`、`tray-update.json` 与个人门户配置登记，见 [部署协议 v1](docs/app-deployment-protocol.md)、[导航协议 v1](docs/app-navigation-protocol.md) 与 [更新隔离协议 v1](docs/update-isolation-protocol.md)。

最小接入只需在项目根放入 `app.tray.json`，不需要链接 Tray SDK 或调整业务代码：

```json
{
  "schemaVersion": 1,
  "id": "local.my-app",
  "name": "我的工具",
  "launch": { "kind": "url", "value": "http://127.0.0.1:9000/" }
}
```

在管理页点击「添加」选择文件；或者：

```sh
swift run trayctl validate /absolute/path/app.tray.json
swift run trayctl register /absolute/path/app.tray.json
```

`register` 把文件交给已安装的正式 Tray 应用，确认名称与打开入口后保存。它不会直接写入共享容器。原有 logo 可用 `trayctl attach-icon app.tray.json icon.png output.tray.json` 加入注册文件，Tray 离线保存图标。详细字段、兼容规则及可交给 AI agent 的接入指令见 [注册协议](docs/registration-protocol.md)。

## 示例入口与本地个人配置

仓库内置四个示例入口（位于 `examples/` 与 `Sources/TrayCore/StarterApps.swift`，采用占位地址，不绑定任何私人服务器）：

| 示例应用 | 示例入口 | 说明 |
| --- | --- | --- |
| Codex Pool | `local.codex.pool-menu` | 原生 macOS 应用（bundle ID）示例 |
| Guitar Daily | `http://127.0.0.1:8787/` | 本机回环网页（可选 SSH 通道）示例 |
| 拾光 | `http://127.0.0.1:7860/` | 内网/本机网页示例 |
| 行间 | `https://server.tail.ts.net:8445/` | Tailscale HTTPS 个人入口示例 |

个人环境配置与开源代码完全分离（已加入 `.gitignore`，可自行备份到私有存储或 NAS）：

- **本机启动恢复**：参考 [Config/launch-adapters.example.json](Config/launch-adapters.example.json) 创建 `local/launch-adapters.json`（或放到 `~/Library/Application Support/Tray/launch-adapters.json`）。`scripts/build-standalone.sh` 会自动将其打入独立版 `Tray.app`。仅检查或 `docker start` 精确登记的容器，不执行导入的 `app.tray.json` 中的任何命令，不拉取/构建镜像、不重启其他应用。
- **ATS 内网 HTTP 例外**：如需探测私网 HTTP IP，可创建 `local/ats-exceptions.json`（含 `insecureHTTPDomains` 数组），`scripts/build-standalone.sh` 会自动合并进 `Info.plist`。
- **个人网页门户与资料采集**：参考 [Config/portal.example.json](Config/portal.example.json) 与 [Config/app-projects.example.json](Config/app-projects.example.json) 创建 `local/portal.json` 与 `Config/app-projects.json`。`scripts/build-personal.py`、`tools/portal_status.py` 与 `tools/app-information.py` 会自动读取个人配置，无需改动任何开源源码。

## 目录

```text
Sources/TrayCore/       注册模型、校验、持久化、示例入口
Sources/TrayApp/        原生管理页、导入、打开应用、配置驱动启动恢复
Sources/TrayShared/     与小组件共用的入口布局
Sources/TrayWidget/     WidgetKit 扩展
Sources/trayctl/        文件验证与注册命令
Tests/TrayCoreTests/    可独立执行的协议验证
Config/                 签名、App Group、Info.plist 与个人配置示例模板
examples/               协议与注册示例文件
docs/                   接入总指南、协议、JSON Schema 与设计文档
local/                  （Git 忽略）个人真实配置与私有运维备份
```

工程由 `scripts/generate-project.py` 确定性生成；新增 Swift 文件后执行一次生成，不需要安装 XcodeGen。

## 个人多端访问

三种访问模式与适配规范见 [部署协议 v1](docs/app-deployment-protocol.md)。协议不会自动启动服务器或同步浏览器数据。

Tailscale 统一入口提供带应用图标、连接状态和手机布局的管理页。前台每 20 秒检测一次；绿色为可访问，红色为未连接或服务异常，黄色为需要授权，灰色为未确认。检测仅访问配置入口的响应头，不查询业务数据。浏览器统一从同源状态接口读取结果，不依赖跨应用 CORS 权限。

入口页检查：`python3 -m unittest Tests.test_personal_access Tests.test_portal_status Tests.test_isolated_deploy` 与 `node --test Tests/test_portal_ui.cjs`。构建后可运行 `python3 scripts/preview-portal.py` 查看本机预览；生产环境始终使用 Tailscale 身份和来源校验。

## 应用更新隔离

支持单 app 独立发布与回退。每个项目使用固定身份的 `tray-update.py`，候选失败不切换，切换后失败只回退目标 app；其他 app 和 Tray 保持运行。见 [更新隔离协议](docs/update-isolation-protocol.md) 与 [更新隔离说明](docs/update-isolation.md)。

Web 应用的统一返回入口见 [应用导航协议 v1](docs/app-navigation-protocol.md)，声明格式见 [导航 schema](docs/tray-navigation.schema.json)。

启动恢复的边界和机制见 [个人应用启动恢复](docs/app-launch-recovery.md)。
