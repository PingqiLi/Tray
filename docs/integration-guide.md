# Tray 应用接入总指南

本指南是 Tray 全套接入协议的总入口，面向准备接入 Tray 的个人应用开发者与 AI agent。它把分散的 6 份子协议整理为**三级接入模型**，明确每一级需要交付的文件、可复制的工具脚本、校验命令，以及 Tray 仓库侧需要同步修改的位置。

Tray 接入不要求链接任何 SDK，也不改变应用内部业务架构；各级协议彼此独立演进。

---

## 一、先选接入级别

| 级别 | 适用场景 | 应用仓库侧产物 | 是否需要改 Tray 仓库 |
| --- | --- | --- | --- |
| **L1：最小入口注册** | 只想把应用加入 macOS 原生 Tray 列表与小组件 | `app.tray.json`（含图标与真实入口） | **否** |
| **L2：完整开发契约** | 由 AI agent 规范开发、维护品牌/存储/发布/恢复的应用 | L1 + `tray-project.json` + 品牌/存储/运维文档 + `scripts/tray-contract.py` | **否** |
| **L3：多端门户与隔离更新** | 需要通过 Tailscale 个人门户（含手机）访问、提供“返回 Tray”导航、支持单应用隔离发布与资料展示 | L2 + `tray-deployment.json` + `tray-navigation.json` + `tray-update.json` + 对应脚本 + 宿主机私有登记 | **仅改本地配置**（在被 Git 忽略的 `local/portal.json` 中登记并重新构建门户，无需修改开源源码） |

---

## 二、协议、声明文件与 Schema 总览

| 所属级别 | 子协议文档 | 声明 / 配置文件 | 存放位置 | JSON Schema | 示例 | 校验方式 |
| --- | --- | --- | --- | --- | --- | --- |
| L1 | [注册协议 v1](registration-protocol.md) | `app.tray.json` | 应用仓库根 | [app-manifest.schema.json](app-manifest.schema.json) | [waylines.tray.json](../examples/waylines.tray.json) | `trayctl validate` |
| L1（可选扩展） | [应用资料协议 v1](app-information-protocol.md) | `app.tray.json` 的 `information` 字段 / 资料目录快照 | 注册文件内或 Tray 快照 | [app-information.schema.json](app-information.schema.json) / [web 版](app-information-web.schema.json) | 见 `tools/app-information.py` 输出 | `trayctl validate-information` |
| L2 | [应用开发协议 v1](app-development-protocol.md) | `tray-project.json` | 应用仓库根 | [tray-project.schema.json](tray-project.schema.json) | [tray-project.example.json](../examples/tray-project.example.json) | `python3 scripts/tray-contract.py check` |
| L3 | [部署协议 v1](app-deployment-protocol.md) | `tray-deployment.json` | 应用仓库根 | [tray-deployment.schema.json](tray-deployment.schema.json) | [tray-deployment.example.json](../examples/tray-deployment.example.json) | `python3 scripts/personal-access.py check` |
| L3 | [部署协议 v1](app-deployment-protocol.md) | `gateway.json`（私有运行配置，不入 Git） | 宿主机/部署根私有目录 | [tray-personal-gateway.schema.json](tray-personal-gateway.schema.json) | [isolation-runtime.example.json](../examples/isolation-runtime.example.json) | `personal-access.py run/enable` 启动前校验 |
| L3 | [应用导航协议 v1](app-navigation-protocol.md) | `tray-navigation.json` | 应用仓库根（发布包随带） | [tray-navigation.schema.json](tray-navigation.schema.json) | [tray-navigation.example.json](../examples/tray-navigation.example.json) | `python3 scripts/tray_navigation.py check --config tray-navigation.json` |
| L3 | [单应用更新隔离协议 v1](update-isolation-protocol.md) | `tray-update.json` | 应用仓库根 | [tray-update.schema.json](tray-update.schema.json) | [tray-update.example.json](../examples/tray-update.example.json) | `tray-contract.py check` 与 `tray-update.py check` |
| L3 | [更新隔离落地](update-isolation.md) | 主机私有 `registry.json`（运维控制面，不入应用包） | 宿主机私有运维目录 | — | [isolation-host.example.json](../examples/isolation-host.example.json) | 宿主机 `isolated-deploy.py` 校验 |

> [!NOTE]
> `app.tray.json` 是唯一由 Tray 原生应用直接读取的注册文件（含可选 `information` 字段）。其余 `tray-*.json` 文件均为应用项目声明或部署工具资料，**不要**把它们的内容塞进 `app.tray.json`。

---

## 三、可复制脚本与隐式依赖对照表

以下工具全部基于 Python 标准库 / 原生浏览器 JS，无 Tray SDK 依赖。每个应用携带自己的独立副本，**不得**在运行时共享另一应用的可变脚本目录。

> [!IMPORTANT]
> 复制到目标项目的 `scripts/` 目录时，请注意下表中的**目标文件名**与**同目录依赖**（部分脚本按固定文件名检查或导入同目录模块）。

| Tray 仓库源文件 | 目标应用路径 | 同目录隐式依赖 | 用途与常用命令 |
| --- | --- | --- | --- |
| `tools/app-contract.py` | `scripts/tray-contract.py` | 若 `tray-project.json` 启用 `deployment`，需同目录 `personal-access.py`；若启用 `deployment.isolation`，需同目录 `tray-update.py` 与 `isolated-deploy.py` | L2 离线契约检查、本地候选打包与校验：`check` / `prepare --target <名>` / `verify-release <目录>` |
| `tools/personal-access.py` | `scripts/personal-access.py` | 若部署声明启用 `navigation`，需同目录 `tray_navigation.py` 与 `tray-navigation.js` | L3 部署声明校验与个人 HTTPS 适配网关：`check` / `run` / `enable` / `disable` |
| `tools/tray_navigation.py` | `scripts/tray_navigation.py` | 同目录 `tray-navigation.js` | L3 导航声明检查与静态入口 HTML 注入：`check` / `inject` |
| `tools/tray-navigation.js` | `scripts/tray-navigation.js` | 无 | L3 Shadow DOM“返回 Tray”前端增强脚本 |
| `tools/app-update.py` | `scripts/tray-update.py` | 同目录 `isolated-deploy.py` | L3 单应用隔离发布入口（固定读取 `tray-update.json` 的 `appId`，不接受 `--app`）：`pack` / `check` / `deploy` / `rollback` / `image-update` |
| `tools/isolated-deploy.py` | `scripts/isolated-deploy.py` | 无 | L3 打包/解包与单应用切换逻辑（宿主机运维目录也部署独立受控副本） |

---

## 四、分级接入步骤

### L1：最小入口注册（仅加入 macOS 原生 Tray）

1. **确定稳定 ID**：采用 `local.<项目名>`（小写字母、数字、点、连字符，发布后不改）。
2. **编写 `app.tray.json`**：必填 `schemaVersion: 1`、`id`、`name`、`launch`（`url` 或 `bundleID`）。详见 [注册协议 v1](registration-protocol.md)。
3. **打包真实图标（强烈建议；L2 为必填）**：
   - 应用图标统一使用 **1:1 正方形、圆角矩形外轮廓（圆角比例 `17/64`，即 128×128 下 34px 圆角、保留透明四角）**，保持各应用独立品牌图形与配色。
   - 在 Tray 仓库执行：
     ```sh
     swift run trayctl attach-icon /path/to/app.tray.json /path/to/logo.png /path/to/app.tray.json
     ```
4. **校验与导入**：
   ```sh
   swift run trayctl validate /absolute/path/to/app.tray.json
   # 获得用户授权后再执行注册（交给 Tray.app 界面确认保存，不直接写注册表）：
   swift run trayctl register /absolute/path/to/app.tray.json
   ```

### L2：完整项目开发契约

在 L1 基础上补齐项目工程规范，详见 [应用开发协议 v1](app-development-protocol.md)：

1. **目录与忽略规则**：使用独立的 `release/` 与 `storage/`（区分 `production/` 与 `development/`），在 `.gitignore` 中忽略 `/release/`、`/storage/`、`.env`、`.env.*`（保留 `!.env.example`）。
2. **三份规范文档**：交付品牌色卡与设计风格（如 `docs/brand.md`）、存储位置与备份恢复（如 `docs/storage.md`）、发布与运维诊断（如 `docs/operations.md`），并在 `README.md` 与 `AGENTS.md` 中链接。
3. **编写 `tray-project.json`**：对照 [tray-project.schema.json](tray-project.schema.json) 和 [tray-project.example.json](../examples/tray-project.example.json) 填写文档路径、品牌源资源、存储条目、构建目标与源码封存根（`sourceRoots`）。
4. **复制脚本并执行离线检查**：
   - 复制 `tools/app-contract.py` 到目标项目 `scripts/tray-contract.py`。
   - 注意：`tray-contract.py check` 强制要求 `app.tray.json` 包含有效的 `iconPNG`（≤ 64 KiB、≤ 512×512 PNG），且要求 `release` 与 `storage` 均被 Git 忽略。
   - 执行：
     ```sh
     python3 scripts/tray-contract.py check
     python3 scripts/tray-contract.py prepare --target <目标名>
     ```

### L3：个人多端部署、统一导航与隔离更新

在 L2 基础上完成**应用仓库侧**、**宿主机侧**与 **Tray 仓库侧**三步：

#### 1. 应用仓库侧
- **部署声明**：编写 `tray-deployment.json`（参见 [app-deployment-protocol.md](app-deployment-protocol.md) 与 [tray-deployment.example.json](../examples/tray-deployment.example.json)），完整声明 `local` / `personal` / `public` 三种模式。
- **返回导航（Web 应用）**：编写 `tray-navigation.json`（参见 [app-navigation-protocol.md](app-navigation-protocol.md) 与 [tray-navigation.example.json](../examples/tray-navigation.example.json)），并在 `tray-deployment.json` 的 `modes.personal.navigation` 中引用；复制 `tools/tray_navigation.py` 与 `tools/tray-navigation.js` 到 `scripts/`。
- **更新隔离**：编写 `tray-update.json`（参见 [update-isolation-protocol.md](update-isolation-protocol.md) 与 [tray-update.example.json](../examples/tray-update.example.json)），并在 `tray-project.json` 的 `deployment.isolation` 中引用；复制 `tools/personal-access.py`、`tools/app-update.py`（改名为 `scripts/tray-update.py`）和 `tools/isolated-deploy.py` 到 `scripts/`。
- **离线验证**：
  ```sh
  python3 scripts/tray_navigation.py check --config tray-navigation.json
  python3 scripts/personal-access.py check --manifest tray-deployment.json
  python3 scripts/tray-contract.py check
  ```

#### 2. 宿主机侧（首次部署）
- 在宿主机私有目录配置该应用独立的 `gateway.json`（见 [tray-personal-gateway.schema.json](tray-personal-gateway.schema.json) 与 [isolation-runtime.example.json](../examples/isolation-runtime.example.json)），并在宿主机私有 `registry.json` 登记唯一 `appId`、部署根、端口、候选端口、服务与命令模板（见 [update-isolation.md](update-isolation.md) 与 [isolation-host.example.json](../examples/isolation-host.example.json)）。
- 通过单应用打包与校验后初始化安装，并仅添加该应用自己的 Tailscale Serve HTTPS 端口映射（禁止 `serve reset`，禁止开启 Funnel）。

#### 3. Tray 本地配置登记（让应用登上个人网页门户与资料视图）
> [!IMPORTANT]
> 仅执行 `trayctl register` 只会更新本机 macOS 原生 Tray 列表。若希望新应用出现在 **Tailscale 个人网页门户**、具备**门户状态灯**并被**资料采集器**收录，无需修改任何 Tray 源码，只需更新本地私有配置（已被 `.gitignore` 忽略）并重新构建/发布 `local.tray` 门户：

1. **门户图标**：将 128×128 透明圆角 PNG 放入本地图标路径（圆角 `34/128`），在 `local/portal.json` 的 `iconSource` 指向该文件。
2. **登记个人门户配置**：在 `local/portal.json`（模板见 [Config/portal.example.json](../Config/portal.example.json)）的 `apps`（或 `services`）数组添加一项，写明 `id`、`name`、`description`、`url`、`probeIP`、`icon`、`iconSource` 及可选的 `directory`、`host`、`service`、`collectInformation`。
3. **登记资料采集列表（若开启 `collectInformation: true`）**：同步在 `Config/app-projects.json`（模板见 [Config/app-projects.example.json](../Config/app-projects.example.json)）的 `apps` 中登记 `directory`、`host`、`service`。
4. **重新采集、测试并单应用发布 Tray 门户**：
   ```sh
   swift build --product trayctl
   python3 tools/app-information.py
   .build/debug/trayctl validate-information build/app-information/native.json
   python3 scripts/build-personal.py
   python3 -m unittest Tests.test_personal_access Tests.test_portal_status Tests.test_isolated_deploy Tests.test_app_information
   node --test Tests/test_portal_ui.cjs
   # 打包、校验并通过 local.tray 单应用隔离流程部署（不触碰其他应用）：
   python3 scripts/tray-update.py pack --source build/personal-portal --bundle /tmp/tray-portal.tgz --version <版本>
   python3 scripts/tray-update.py check --bundle /tmp/tray-portal.tgz
   python3 scripts/tray-update.py deploy --bundle /tmp/tray-portal.tgz
   ```

---

## 五、统一验收口径与红线

- **四层结果分开报告**：① 静态/离线检查通过；② 本地候选已打包（`status: "prepared"`）；③ 宿主机部署与 HTTPS/身份校验通过；④ 真机（如 iPhone Safari）与持久化/恢复实测通过。任何前一层都不能代替后一层。
- **注册状态分开报告**：“`trayctl validate` 通过”、“`trayctl register` 已交给 Tray 审核”和“用户已在 Tray 界面保存”是三个独立结果；agent 不得直接改写 Tray 注册表文件。
- **严格隔离**：单应用更新只能操作本 `appId` 登记的组件，不得重启或重配其他应用、Tray 门户或 Tailscale Serve 其他映射。
- **不提交私有内容**：运行数据（`storage/`）、发布产物（`release/`）、真实凭据与 `gateway.json`（含 `allowedUsers` 等私网配置）不得提交到 Git 或混入普通发布包。

---

## 六、可直接交给 AI Agent 的接入指令

按本次任务的接入级别复制对应一段，并将 `<TRAY_ROOT>` 替换为本机 Tray 仓库路径即可。

### 模板 A：L1 最小注册（仅加入 macOS Tray）

> 为本项目添加 Tray 入口注册文件 `app.tray.json`，遵循 `<TRAY_ROOT>/docs/integration-guide.md` 的 L1 要求与同目录 `registration-protocol.md`。使用稳定的 `local.<项目名>` ID；网页填写真实的 HTTP/HTTPS 入口（不含凭据），原生应用填写真实 bundle ID。优先用 `swift run trayctl attach-icon` 打包项目自有图标（1:1 正方形，128px 下 34px 圆角，透明四角），不得臆造替代图标。在 README 写明启动与网络前提。执行 Tray 的 `trayctl validate` 校验；未获明确授权时不要执行注册、部署或变更运行中服务，不得引入 Tray SDK 或直接修改 Tray 注册表。

### 模板 B：L2 完整开发契约（推荐新建应用）

> 按 Tray 应用开发协议创建和交付本项目，总指南见 `<TRAY_ROOT>/docs/integration-guide.md`（L2），细则见同目录 `app-development-protocol.md` 与 `registration-protocol.md`。交付独立品牌色卡、设计风格与圆角矩形母版图标（圆角比例 17/64，透明四角）；默认在项目根使用 `release/<版本>/` 与 `storage/<环境>/`（隔离开发与正式数据，平台不允许时记录实际位置与替代方案）；提供 `docs/brand.md`、`docs/storage.md`、`docs/operations.md`、`app.tray.json`、`tray-project.json`（符合 `docs/tray-project.schema.json`），并复制 `tools/app-contract.py` 为 `scripts/tray-contract.py`。确保 `trayctl validate` 与 `python3 scripts/tray-contract.py check` 通过，必要时执行 `prepare` 准备候选包。不得提交运行数据或凭据，不得直接写 Tray 注册表；如实区分静态检查、候选构建、部署与真机验收结果。

### 模板 C：L3 完整接入（含个人多端访问、返回导航与单应用隔离更新）

> 按 `<TRAY_ROOT>/docs/integration-guide.md` 的 L3 要求完整接入本项目：除 L2 交付外，补齐 `tray-deployment.json`（声明 local/personal/public）、`tray-navigation.json`（Web 应用提供固定目标“返回 Tray”链接）与 `tray-update.json`（单应用隔离更新），按对照表将参考脚本复制到本项目 `scripts/` 并通过全部离线校验（`tray_navigation.py check`、`personal-access.py check`、`tray-contract.py check`）。部署与宿主机登记仅在明确授权下执行，且只能操作本 `appId`；禁止 `tailscale serve reset`、禁止开启 Funnel、禁止影响其他应用和 Tray。如需要上线至 Tray 个人网页门户与资料视图，请按总指南第四节“Tray 本地配置登记”清单同步更新 `local/portal.json` 并单独汇报未执行的真机验收项。
