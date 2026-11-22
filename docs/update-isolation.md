# 更新隔离落地指南

完整协议条款见 [单应用更新隔离协议 v1](update-isolation-protocol.md)。

## 运行模型

宿主机入口层支持两种受控隔离运行方式：
- **独立容器模式**：每个应用独占一个轻量入口容器，只读挂载自己的发布目录，配置固定镜像 ID 与内存/CPU/进程上限。
- **共用访问容器 + 独立进程模式**：在一个稳定基础设施容器内为每个应用运行独立 UID/GID 的入口进程，各自拥有独立的不可变发布目录、配置、端口和回退记录。单应用更新仅切换目标进程，不重启基础设施容器、其他入口或业务容器；候选校验仍使用仅挂载目标 app 的临时容器，验证完毕即移除。

## 日常单应用发布命令

每个项目仓库在根目录提供 `tray-update.json`（模板见 [examples/tray-update.example.json](../examples/tray-update.example.json)），并将 `tools/app-update.py` 复制为 `scripts/tray-update.py`、`tools/isolated-deploy.py` 复制为 `scripts/isolated-deploy.py`。CLI 固定读取本项目的 `appId`，不接受 `--app` 参数。

以 Tray 个人门户（`local.tray`）为例：

```sh
python3 scripts/build-personal.py
python3 scripts/tray-update.py pack --source build/personal-portal --bundle /tmp/tray-release.tgz --version <版本>
python3 scripts/tray-update.py check --bundle /tmp/tray-release.tgz
python3 scripts/tray-update.py deploy --bundle /tmp/tray-release.tgz
python3 scripts/tray-update.py rollback
```

对于已登记的后端 Docker Compose 服务，还支持 `image-update`（仅使用本地已存在的不可变镜像 ID，禁止构建、拉取或整栈重启）。

## 首次宿主机登记

1. 在宿主机私有 `registry.json`（模板见 [examples/isolation-host.example.json](../examples/isolation-host.example.json)）登记唯一 `appId`、`root`、`service`、`port`、`candidatePort`、`configTemplate`、`command` 与固定 `image`；该文件属于宿主机运维控制面，不能由应用发布包覆盖。
2. 准备本应用私有的运行配置模板（模板见 [examples/isolation-runtime.example.json](../examples/isolation-runtime.example.json)）。
3. 在应用仓库准备 `tray-update.json`，打包并通过 `check` 后，在宿主机执行：
   ```sh
   python3 /path/to/isolated-deploy.py install --app <登记ID> --registry <私有注册表> --bundle <已校验单app包>
   ```
   `install` 仅允许初始化尚不存在的目标服务，不会覆盖运行中的实例。
4. 显式配置该应用自己的 Tailscale Serve HTTPS 端口映射，不修改其他应用的映射，禁止 `tailscale serve reset` 或开启 Funnel。
