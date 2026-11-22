# Tray 单应用更新隔离协议 v1

日期：2026-10-15（属于接入体系的 **L3**，总览与脚本复制对照表见 [Tray 应用接入总指南](integration-guide.md)）。访问模式、注册格式与更新隔离独立演进。约束所有受控的 local/personal/public 正式更新：一次发布只能操作一个稳定 `appId` 的已登记组件，不得因更新应用而重启、替换或重新配置其他应用及 Tray。

## 身份、运行与文件边界

每个项目在仓库根提供 `tray-update.json`，完整 Schema 见 [tray-update.schema.json](tray-update.schema.json)，标准示例见 [tray-update.example.json](../examples/tray-update.example.json)。包含固定字段：`schemaVersion: 1`、`appId`、`scope: "single-app"`、`sharedRuntime: false`、`hostRegistry`，远端宿主机更新还须提供 `sshHost`（登记的 SSH 别名）与 `hostTool`（宿主机 `isolated-deploy.py` 绝对路径）。

项目仓库内复制 `tools/app-update.py` 为 `scripts/tray-update.py`，并复制 `tools/isolated-deploy.py` 为 `scripts/isolated-deploy.py`。项目 CLI 不接受 `--app` 参数，发布包内的 `appId` 必须与 `tray-update.json`（及可选 `tray-project.json`）匹配；主机注册表为独立私有配置，不能由发布包覆盖。Tray 入口页使用独立 `local.tray` 身份。

每个app独占部署根、不可变release、运行配置、服务身份、端口、日志与回退记录；部署根不得嵌套或重叠。静态产物与数据分开，运行代码不得从另一app或共享可变源码目录加载。公共适配器更新必须逐app交付独立版本，不能原地替换一份共享脚本。原始媒体、谱与外部数据库等共享输入按原协议声明，只读输入不能被更新包覆盖。

Ray入口使用固定镜像ID，不使用浮动tag。允许两种受控运行方式：独立容器，或稳定基础设施容器中的独立 app 进程。独立容器每入口上限256MiB、0.5CPU、64进程，只挂载自己的目录。共用容器时每 app 使用唯一 UID/GID、自己的只读发布根，根目录权限阻止其他 app 读取；只有监护进程可以读取控制文件，app 不可写入或选择其他 app 的命令。普通 app 更新只切换一个进程，不能更新监护程序、共享镜像或重启公共容器；共享基础设施更新必须作为独立运维操作。候选仍为目标 app 独立容器。四入口共用容器总限1GiB/2CPU/260任务，每进程地址空间限256MiB、64任务、512文件描述符；进程地址空间限制不等同独立容器的硬物理内存与CPU限额。两种方式均不挂Docker socket，业务镜像在独立构建环境准备；受控部署不在生产主机构建或拉取镜像。Mac手机服务独立launchd，采用后台低优先级/低优先级IO和文件句柄上限；不把这些设置描述为Mac硬内存配额。

## 发布流程

1. 构建本app内容，pack生成带appId/版本/逐文件SHA的单app包。禁止运行数据、凭据、链接、越界路径、未声明文件或包内部署命令。
2. check完全离线；真实deploy必须明确指定本项目入口。上传后再校验SHA和归属，保存到新release，不覆盖旧release和数据。
3. 用独立回环候选端口启动目标app候选，检查进程仍存活和健康。候选失败则拒绝切换，原服务保持运行。
4. 仅切换已登记的目标容器/launchd；URL、Tailscale Serve和其他服务不重设。切换失败只恢复该目标的旧实例/旧plist；不尝试重启别的app来修复。
5. 发布前后核对其他入口、业务容器的ID/启动时间/重启计数，及Serve配置；核对原本健康的其他入口仍可访问。短时切换锁避免两个受控发布互相误判，构建与打包不占用切换锁。
6. 保存成功/失败与回退收据；旧发布和旧实例不自动清理。数据格式升级仍须遵守各app备份与迁移要求，镜像回退不等于数据库回退。

## 后端与外部依赖

Docker后端仅允许登记的本app Compose项目与准确service；校验Compose文件SHA、服务归属、现行解析配置hash与运行实例一致。只使用已存在的不可变镜像ID，执行up --no-deps --no-build --pull never及准确service。配置或环境不一致时拒绝，不猜测缺失的环境变量。失败只恢复该service镜像，保留其他app和同app未选择组件。

禁止compose down、全项目restart、--remove-orphans、全局prune、全局修改DNS/Serve、发布时批量改Tray注册。共享代理、GPU主机与第三方基础设施是受保护依赖，不能借某app更新重启或升级。Pool的控制器、代理、Remote及原生界面继续按其既有连续运行规则维护；手机更新工具没有这些组件的发布权限。

首次Docker登记使用主机工具install，只允许尚不存在的本app服务；不是覆盖已运行实例的捷径。主机登记须分配独立root/端口/服务、受控命令、私有配置模板与固定镜像。Mac已有独立单app安装器；新的宿主登记不从未审查的发布包导入权限。

## 验收与实际范围

要分别验证：错误app包拒绝；SHA/路径/链接拒绝；候选失败不切换；切换后失败仅回退目标；成功更新/手动回退不操作peer；后端命令仅选择本app service。线上故障演练使用入口候选/静态发布，不对真实业务数据、订阅reset、照片处理任务或GPU执行测试。

该协议约束登记组件及指定部署工具；普通应用发布不得包含主机系统、Tailscale或共享基础设施升级。需要改变组件归属、环境、存储或依赖时先完成明确的迁移设计，不能绕过隔离工具用全局命令完成。

上传先由主机为本app分配磁盘incoming路径，不把应用包放进Ray的内存型/tmp。上传/发布前检查磁盘余量，候选启动前检查Linux可用内存；余量不足时拒绝发布。部署进程降低CPU调度优先级；这些措施不改变其他app的运行设置。

手动回退也必须符合独立挂载边界；迁移前的共享runtime只留作历史证据，不能通过普通rollback重新启用。回退收据记录实际恢复的发布路径和版本，不能继续指向已撤销的新版本。
