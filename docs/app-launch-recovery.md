# 应用启动恢复机制

Tray 独立管理版支持按本机受信任配置为指定已登记入口提供「启动 / 重试」恢复能力：入口不可达时显示「启动」，可达时显示状态，菜单保留「启动并打开」。启动中禁用重复操作；启动失败的「重试」重新启动失败的同一入口，不只是刷新列表。入口已更换或移除时只重新读取，不能重试旧目标。

启动与首次部署分开：本机制仅检查或启动已有容器/受控入口进程，不安装依赖、不构建或拉取镜像。缺少部署时明确要求先完成应用部署，不把失败视为成功。

## 配置与隔离边界

- **配置来源**：由应用所有者在本机维护 `local/launch-adapters.json`（构建独立版时由 `scripts/build-standalone.sh` 打入 App 资源）或 `~/Library/Application Support/Tray/launch-adapters.json`。模板见 [Config/launch-adapters.example.json](../Config/launch-adapters.example.json)。
- **零外部信任**：绝不接受导入 `app.tray.json` 中的主机、命令、镜像、容器名或端口转发。只有当已登记应用的 `(appId, launch.value)` 精确匹配本机配置项时，才允许触发启动恢复；其他 `appId` 或修改过入口地址的项目自动退回普通打开行为。
- **SSH 约束**：支持在配置中声明多条 SSH 连接（例如 Tailscale SSH 与同一已知主机密钥的局域网后备），按顺序尝试；强制 `BatchMode=yes`、`StrictHostKeyChecking=yes` 与显式超时，不自动接受未知主机密钥。
- **最小操作面**：先检测入口健康，已就绪则直接打开。必须恢复时仅 `docker inspect` 精确登记的容器名：`running` 不修改，仅 `exited`/`created` 执行精确 `docker start`，`missing`/`paused`/`restarting` 直接报错拒绝；若为共用访问容器中的独立网关进程，调用宿主机已登记的 `gateway-control.py ensure --app <appId>`，不重启共享容器或其他应用。无 `restart`、`compose down/up`、Tailscale Serve 变更或镜像拉取。

## 自动化验证

`scripts/check.sh` 覆盖核心编译、状态探针与启动恢复检查：使用本地临时 HTTP 夹具、临时 `TRAY_LAUNCH_ADAPTERS` 配置与假 Docker CLI，验证运行中复用、停止后单容器启动、未部署/异常状态拒绝、未匹配入口拒绝、健康体校验、超时与任务取消，不触碰真实宿主机或业务容器。
