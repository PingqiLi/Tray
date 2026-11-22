# Tray 部署协议 v1

本协议定义应用的访问范围和可部署交付（属于接入体系的 **L3**，总览与脚本复制对照表见 [Tray 应用接入总指南](integration-guide.md)）。它与注册协议 v1、开发协议 v1 独立演进；Tray 当前仍只负责打开入口，不自动部署、启动服务、同步数据或管理身份。

## 三种模式

| 模式 | 范围 | 数据与运行要求 |
| --- | --- | --- |
| local | 当前设备 | 服务仅监听回环；原生界面可直接打开；明确浏览器与本机存储范围 |
| personal | 明确授权的个人设备 | 共享后台或声明设备独立状态；本轮使用 Tailscale Serve HTTPS + 用户身份白名单；不得启用 Funnel |
| public | 公网可达 | 另行声明匿名/登录/分享/管理员权限、隔离、限流、费用与公开范围；不是默认匿名可写 |

运行类型（原生、静态、容器）和部署位置（本机、自有服务器、云端）与访问模式独立。项目不必支持所有模式，但必须分别声明 supported 与原因。不能把协议声明、静态检查、主机可达和 iPhone 真机验收混成一个状态。

## 声明与身份

项目维护 `tray-deployment.json`（提交到 Git），格式见 [tray-deployment.schema.json](tray-deployment.schema.json)，完整示例见 [tray-deployment.example.json](../examples/tray-deployment.example.json)。它不增加 `app.tray.json` 的字段，不由 Tray 运行时读取。`schemaVersion: 1`，`appId` 与项目/注册声明一致；`defaultMode` 是当前交付选择；`modes` 必须包含 `local`、`personal`、`public`。

每个模式声明 `supported`、`authentication`、`dataScope`（不支持时必须给出 `reason`）；个人模式还必须记录 `origin`（精确 HTTPS 来源，无尾斜线）、`host`、`transport`（`tailscale-serve`）、`authorization`（`owner-login`）、`funnel`（`false`）、`runtimeKind`（`proxy` / `static` / `pool`）、`runtimeHost` 和 `operationsDocument`。个人入口必须指向真实主机，不接受通配域名。示例中的地址不自动成为正式入口。

应用身份不随端口、名称或模式改变。同一应用的开发/测试/正式实例要明确标识并隔离。单入口的注册协议 v1 只保存选定入口；保留 `app.local.tray.json` 与 `app.personal.tray.json` 供明确选择，不自动替换用户已保存注册。不能把手机 bundle ID 当作 macOS Tray 的启动入口。

## personal 参考适配

`tools/personal-access.py` 可复制为目标项目的 `scripts/personal-access.py`，不要求 Tray SDK。`check` 只读取项目 `tray-deployment.json`；`run`/`enable`/`disable` 是显式运行/网络变更命令，离线检查和候选构建不得调用。

私有运行配置 `gateway.json`（默认路径 `storage/production/personal/gateway.json` 或宿主机私有目录，**不得提交到 Git 或混入普通发布包**）遵循 [tray-personal-gateway.schema.json](tray-personal-gateway.schema.json)，示例见 [isolation-runtime.example.json](../examples/isolation-runtime.example.json)。包含 `kind`（`proxy`/`static`/`pool`）、固定 `origin`、回环 `port`、`allowedUsers`，以及按类型必填的 `upstream`（可选兼容 `upstreamOrigin`）或绝对路径 `root`（`pool` 还需独立的 `assets`）。

访问链路：iPhone Safari → Tailscale Serve（HTTPS，仅 tailnet）→ 127.0.0.1 适配服务 → 既有后台/静态应用。Serve 清除外来身份头再附加 Tailscale-User-Login；适配服务对所有业务请求检查精确 Host、身份白名单与 Origin。仅本机回环健康检查免身份。局域网/公网不得直接访问适配端口；不能在公网监听后信任可伪造的身份头。标记设备没有个人用户头，默认拒绝。网络访问控制与用户身份检查共同确定权限，加入 tailnet 不自动获得应用授权。

只新增指定 HTTPS 端口；已有 Serve/Funnel/SSH 转发配置必须保留，端口冲突拒绝覆盖，禁止 serve reset。enable 要校验当前节点 DNSName，disable 只撤销本项目拥有的映射。HTTPS 首次启用如需账号操作，明确报告待用户完成的官方链接，不声称已上线。

旧后台可使用固定 Host/Origin 的兼容网关，但外层必须先验证原始 Host、Origin 和身份，保留内层登录与 CSRF。上游固定为回环或 Tailscale 地址，不允许由请求指定目标。照片等大文件要流式传输并声明大小上限；代理不记录路径、Cookie、上传或身份。静态入口仅服务构建产物，不暴露仓库、状态目录、目录列表或链接文件。

## 数据与设备

共享后台数据在后台所属主机持久化；SQLite 仍在运行服务所在主机，不通过 SMB 远程写库。浏览器清单、偏好、待同步操作必须明确是否同步及恢复方法。相同 appId 不会合并不同来源的浏览器数据。

换协议、域名或端口之前先同步/导出旧来源的未同步记录；新来源保留独立数据，失败操作不得默默删除或自动批量重放。更换后端之前备份数据库、附件与配置，隔离恢复、验证后切换，保留回退入口。使用新来源不自动搬迁用户数据。

## 运维与验收

必须交付启动、停止、状态、日志、主机重启恢复、更新与回退方式。记录每个依赖：Mac 睡眠/关机、NAS 断电/网络、模型服务不在线，分别影响哪些功能。Tailscale 不会唤醒主机；个人模式不提供无条件在线承诺。

验收分层记录：①格式与安全边界测试；②隔离主要流程和手机尺寸；③目标主机部署、HTTPS证书、身份拒绝、登录保护及已有入口兼容；④iPhone在同一账号连接Tailscale，Wi-Fi/蜂窝Safari主要流程、音频/麦克风、上传和持久化。无真机访问能力时明确④待用户验收。不能用尺寸模拟宣称 iPhone Safari 已通过。

后台监听与 HTTPS 配置应能重启恢复；备份与跨设备数据同步要分别验收。public 尚未实现的应用声明 supported=false，不能因为存在个人入口就宣称公网可用。本次不新增云付费服务、不启用Funnel、不变更路由器端口。

参考： https://tailscale.com/docs/features/tailscale-serve 与 https://tailscale.com/docs/reference/tailscale-cli/serve （核查于2026-10-14）。

## 单应用更新隔离

所有模式的正式更新遵循 [更新隔离协议](update-isolation-protocol.md)。一个appId、独立运行目录、候选验证、目标切换、目标回退，并验证其他app及Tray没有被操作。


## 返回 Tray 的统一导航

Web 交付遵循 [应用导航协议 v1](app-navigation-protocol.md)，在入口、子页面、登录与加载失败界面提供固定目标的“返回 Tray”链接。目标由本应用部署声明配置，不依赖历史或请求提供的返回地址；每app独立交付与回退，注册格式 v1 不变。

## 门户展示登记

完成上述个人部署后，如需将新应用加入 Tray 个人网页门户、状态探测与资料视图，还需在 Tray 仓库侧完成显式登记并独立发布 `local.tray` 门户，步骤见 [Tray 应用接入总指南](integration-guide.md)。
