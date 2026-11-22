# Tray 应用资料协议 v1

应用资料是注册协议 v1 的可选 `information` 字段，格式见 [app-information.schema.json](app-information.schema.json)（门户脱敏版见 [app-information-web.schema.json](app-information-web.schema.json)；分级接入总览与 Tray 仓库侧采集登记步骤见 [Tray 应用接入总指南](integration-guide.md)）。旧注册文件和注册表继续有效；用旧文件更新入口时，Tray保留已保存的开发资料。资料更新不改变应用 ID、打开地址、排序或小组件可见性。

## 分开的状态

| 维度 | 字段 | 含义与来源 |
| --- | --- | --- |
| 项目开发状态 | `project.state` | `unknown` 未标记、`development` 开发中、`maintenance` 维护中、`paused` 已暂停。由所有者明确标记 |
| 部署环境 | `deployments[].environment` | `unknown`、`development`、`staging`、`production`；每个部署项独立记录 |
| 访问范围 | `deployments[].mode` | `local`、`personal`、`public`；个人访问不自动等于开发环境 |
| Git 工作区 | `project.repository.workingTree` | 本机只读探测的 `clean`、`dirty`、`unavailable`；不是项目开发状态 |
| 部署记录 | `deployments[].recordState` | 采集时的部署收据或进程元数据，不是永久在线保证 |
| 当前入口 | 原有状态检测 | 只表示该入口可连接；不能用于证明另一个部署实例或登录后功能正常 |

项目可以开发中，同时保留正式部署。没有明确标记时显示未标记，不根据 Git 修改、分支名、端口、个人访问或源码目录存在自动推断。

## Git 关联

标记开发中必须关联仓库：本机 `localPath` 或无凭据的 HTTPS `webURL` 至少一个。支持没有 origin 的本机仓库。远程链接可以由所有者登记；自动识别 origin 时去除用户名、密码、查询参数和片段，已知 Git 托管站的 SSH 地址可转为网页链接。不把上游 origin 冒充个人 fork。

本机可查看目录、分支、提交和工作区状态，并打开目录/远程网页。Git探测只运行固定读取命令，禁用 fsmonitor、hooks、可选索引锁和交互提示，限制时间与输出，不执行 fetch、pull、checkout、commit、reset或凭据刷新。不返回文件名、diff或原始Git配置。读取失败明确显示不可读，不据此更改开发状态。

本机 HEAD 只描述工作区。部署记录没有源码提交时显示未记录，不拿 HEAD、源仓库 package 版本或工作区干净状态推断线上版本。入口网关版本与业务应用版本分开：当前四个隔离入口展示“入口版本”，Balance没有可信版本记录则显示未记录。

## 部署视图

每项具有稳定部署 ID、名称、范围、环境、主机、运行方式和准确入口。可记录组件、版本、依赖、记录状态及 `observedAt`。同一应用可以有多个实例；没有登记/核验的模式不能凭 supported=true 就显示为已运行。

可选 `sourceRevision` 仅填写经过核验的所列部署组件提交；没有证据时为空。新采集记录更新部署观察，保留所有者标记的开发状态、仓库关联及手工登记的额外部署项；较旧快照不能覆盖较新的观察。解除仓库关联后，后续采集不会静默重新关联。

Mac列表的资料按钮打开单应用详情；门户各卡片按需展开资料，另有按主机分组的部署视图。原有入口仍可直接打开，资料读取失败不应阻断应用。状态检测只访问固定入口响应头，不调用应用业务API。

## 原生、门户与更新

Mac使用本机注册记录中的资料，未保存过的应用可从随Tray发布的资料快照补充。开发状态和仓库关联通过Tray界面保存；不直接由其他项目写入Tray私有注册表。本机目录由所有者明确选择；正式沙盒打包后的目录权限与重启恢复仍需实际签名环境验收，当前安装为独立管理版。

门户只读取脱敏快照：移除本机路径，保留 `linkedLocally` 作为本机关联标记；目录只在Mac显示。没有origin时不虚构GitHub链接。网页不会从请求参数接受目录、执行Git/SSH，也不修改项目或部署。资料快照的采集时间与入口实时状态分开显示。

显式更新资料：

```sh
swift build --product trayctl
python3 tools/app-information.py
.build/debug/trayctl validate-information build/app-information/native.json
python3 scripts/build-personal.py
```

采集器只读取明确登记的本机仓库、Tray已有资料、已登记部署收据与服务元数据，不读业务数据或生产凭据。生成 `build/app-information/native.json` 与脱敏的 `web.json`；`--offline` 不连接Ray。普通构建和网页访问均不自动执行采集器。原生构建把native快照放进应用资源；没有快照则显示未知。Xcode工程默认包含空目录，可通过注册资料导入，独立管理版构建自动选择已采集的native快照。

在Mac修改开发资料后，门户需重新采集、构建并通过`tray-update.py`只发布`local.tray`。两者不是实时同步，保存界面会明确提示。后续功能可使用明确的开发状态和仓库关联，不能依赖未提交修改作隐式开关。

资料、UI与入口健康应分别验收。只更新Tray自己的门户和原生程序，不重启应用后台或代理，不修改Serve、Stash或Tailscale配置，也不触发真实reset。
