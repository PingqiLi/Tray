# Tray 注册协议 v1

目的只有两个：为个人应用声明一个稳定身份和一个打开入口。应用不需要知道 Tray 的内部存储，也不需要为小组件增加接口。

本协议是接入体系中的 **L1（最小入口注册）**。若要按完整开发契约、个人多端部署、返回导航或单应用隔离更新接入，请先看总入口 [Tray 应用接入总指南](integration-guide.md)。开发约定与本注册文件格式分别演进；下列核心字段和 Tray 的职责保持不变。

## 注册文件

建议命名为 `<app>.tray.json`（项目根目录默认 `app.tray.json`），使用 UTF-8，最大 256 KiB。JSON Schema 位于 [app-manifest.schema.json](app-manifest.schema.json)；实际导入还会校验 URL 不包含内嵌账号和密码。

| 字段 | 必填 | 规则 |
| --- | --- | --- |
| `schemaVersion` | 是 | 当前固定为整数 `1` |
| `id` | 是 | 100 字符以内的小写字母、数字、点、连字符；建议 `local.项目名`，发布后不要改 |
| `name` | 是 | 最多 40 字符，不能全为空白 |
| `launch.kind` | 是 | `url` 或 `bundleID` |
| `launch.value` | 是 | HTTP/HTTPS 网址，或原生应用 bundle ID |
| `subtitle` | 否 | 最多 100 字符的用途说明，小组件空间不足时截断 |
| `iconPNG` | 否（L2 必填） | Base64 编码的 PNG，最大 64 KiB、512×512；优先显示并保留原图颜色。推荐 128×128、圆角比例 `17/64`（34px）、透明四角；L2 静态检查（`tray-contract.py`）视其为必填 |
| `symbol` | 否 | 缺少原图标时的 SF Symbols 占位名称，不填默认用 `app` |
| `tint` | 否 | 兼容保留的 `#RRGGBB` 颜色字段；简洁版不重着色原图标 |
| `information` | 否 | 可选的应用开发与部署资料扩展，结构见 [应用资料协议 v1](app-information-protocol.md) 与 [app-information.schema.json](app-information.schema.json) |

网页示例：

```json
{
  "schemaVersion": 1,
  "id": "local.my-notes",
  "name": "随记",
  "subtitle": "写下想到的事",
  "symbol": "note.text",
  "tint": "#3469CB",
  "launch": { "kind": "url", "value": "https://example.com/notes/" }
}
```

原生应用示例：

```json
{
  "schemaVersion": 1,
  "id": "local.my-native-app",
  "name": "我的原生应用",
  "launch": { "kind": "bundleID", "value": "com.example.MyNativeApp" }
}
```

无需手工填写 Base64。用下面的命令把应用现有图标缩小为 128×128 PNG 并打包到一个注册文件：

```sh
swift run trayctl attach-icon app.tray.json /path/to/logo.png app-with-icon.tray.json
swift run trayctl register app-with-icon.tray.json
```

也支持读取 macOS `.icns` 和 JPEG。原图的比例与透明度保留。图标随注册文件保存，移动源码仓库或网页离线时仍能显示；小组件不读取其它项目目录，也不临时访问网页下载 favicon。

四个默认入口的图标采用 [协调方案](app-icons.md)：拾光直接保留原品牌 SVG；Codex Pool 保留层叠意象，行间保留指南针并调整颜色，Guitar Daily 新增吉他图形。资源由 Tray 维护，未修改这四个应用的仓库或部署。

`bundleID` 可以通过 `defaults read '/path/My App.app/Contents/Info' CFBundleIdentifier` 查到。入口使用应用身份而不是安装路径，方便移动应用位置。

## 注册与更新

1. AI agent 在新应用仓库里生成注册文件，使用 `trayctl validate` 验证。
2. 用户在 Tray 中选择文件，或执行 `trayctl register 文件路径`。
3. Tray 展示应用名称和入口；用户保存后写入 App Group，通知 WidgetKit 重新读取。
4. 以后变更端口、域名、名称或图标时，使用同一个 `id` 重新导入。排序和隐藏偏好保留。

注册不会打开应用。显示顺序由用户维护，首个可见应用用于小号小组件；中号显示前四个，大号显示前八个，超出时提供管理入口。隐藏不卸载；移除只删除 Tray 的注册信息。

仅 Tray 主应用写注册表，Widget 扩展只读。通过原子文件替换让扩展读到完整的旧版或新版文件。损坏注册表会报错，不用默认数据覆盖；主应用读取失败时禁用持久化，避免抹掉原文件。

## 打开行为

小组件使用 `tray://open/<id>`。Tray 根据当前注册表查找 ID，再通过系统打开已登记的网址或应用。链接不能附带任意目标地址。已移除应用的旧链接会提示重新添加或更新小组件。

注册文件不提供 shell 或服务启动指令，也不获取登录凭据。用户点击 Guitar Daily 的内置本机入口时，独立管理版可使用固定 SSH 参数建立已有通道，再检查 `/api/health` 的 `ok: true` 后打开页面。此能力仅匹配 `local.guitar-daily` 与 `http://127.0.0.1:8787/`，无需重新导入旧注册；入口被修改时退回普通网页打开行为。它不更新或重启 Ray 部署，拾光继续使用自己的登录流程。这些前提可以写在项目 README 或 `subtitle` 中。

## 可扩展性

- 新应用和 Tray 的业务源码没有依赖关系；增减原生 Tray 入口不需要重新编译小组件。（若同时要登上个人网页门户与资料视图，Tray 仓库侧登记步骤见 [接入总指南](integration-guide.md)。）
- v1 除上述字段（含可选 `information` 扩展）外，接受并忽略其余未知 JSON 字段；未知字段不会持久化。声明文件仍留在应用自己的仓库里，作为接入资料的来源。
- v1 不支持的 `schemaVersion` 或 `launch.kind` 会明确拒绝，不猜测其含义。
- 后续如有必要，可扩充打开类型或小组件配置。破坏兼容的改变必须升级协议版本，并提供迁移。
- 注册协议不包含摘要、推送、自动发现、插件代码、命令执行或通用服务管理；状态探测和固定的个人启动适配由 Tray 自身实现。

## 应用资料扩展

注册 v1 可以附带可选的 `information` 字段，结构见 [应用资料协议 v1](app-information-protocol.md) 与 [app-information.schema.json](app-information.schema.json)。它记录项目开发状态、Git 关联和多个部署实例。旧文件不含该字段仍可导入；使用不含 `information` 的文件更新入口时，Tray 保留所有者已保存的开发资料。开发中不由 dirty Git 自动推断；本机路径不进入门户快照。

## 给以后创建应用的 AI agent

仅需 **L1 最小注册**时，可以把下面这段加入新项目的开发要求（如需 L2 开发契约或 L3 多端门户/隔离更新，请使用 [接入总指南](integration-guide.md) 中的对应模板）：

> 为本项目添加 Tray 接入文件 `app.tray.json`，遵循 `<TRAY_ROOT>/docs/registration-protocol.md`（总览见同目录 `integration-guide.md`）。使用稳定的 `local.<项目名>` ID；网页填写真实的 HTTP/HTTPS 入口（不含凭据），原生应用填写真实 bundle ID。只要求 `schemaVersion`、`id`、`name` 和 `launch`，其它字段按需添加。有自己的 logo/favicon 时，用 `trayctl attach-icon` 将图标打包进注册文件（推荐 128×128、圆角比例 `17/64`、透明四角），不能用臆造的品牌图标替代。入口有启动或网络前提时写入本项目 README。执行 Tray 的 `trayctl validate` 校验，不执行注册、部署或改变已有服务。接入不得引入 Tray SDK 依赖，不得直接写 Tray 注册表。

