# Tray 应用导航协议 v1

面向经 Tray 打开的 Web 应用（属于接入体系的 **L3**，总览与脚本复制对照表见 [Tray 应用接入总指南](integration-guide.md)）。导航协议与注册 v1、部署 v1、更新隔离 v1 独立演进；不增加 `app.tray.json` 字段，不要求 Tray SDK，也不把应用业务搬入 Tray。

## 用户行为

手机托管应用默认直接显示应用内容，顶部“返回 Tray”按钮为可选项。应用可自行决定是否提供门户链接及其位置。直接打开详情时，应用应提供返回上一级或应用首页的入口；弹层应提供关闭操作。

选择提供门户链接时，使用有文字的“返回 Tray”链接。它是前往固定首页的链接，不调用 `history.back()`，不依赖 referrer、浏览器历史、查询参数或本地存储中的任意返回地址。

使用同标签页的原生链接，保留浏览器后退和应用现有的离开页面保护。不自动保存、提交、注销或清空数据，不触发 reset。按钮触控区域至少44×44 CSS像素，具备清晰文字、键盘焦点和明暗对比；导航占据正常文档布局，不能遮住上传、播放、弹窗或底部工具栏。

## 部署声明

仅选择启用参考导航组件的项目维护 `tray-navigation.json`，格式见 [tray-navigation.schema.json](tray-navigation.schema.json)，示例文件见 [tray-navigation.example.json](../examples/tray-navigation.example.json)：

```json
{
  "schemaVersion": 1,
  "appId": "local.example",
  "homeURL": "https://device.tail.ts.net/",
  "viewportSelectors": []
}
```

`appId` 与项目和发布身份一致。`homeURL` 是应用所有者在构建/部署时选定的完整首页地址：personal/public 使用 HTTPS；local 可使用已部署本机门户的回环 HTTP 地址。不得假设首页与应用同域、同端口，也不得把当前应用的 `/` 当成 Tray。禁止内嵌凭据、查询、片段和非HTTP协议。各模式可独立选择是否启用导航。独立使用、未接入 Tray 的交付无需凭空增加远程依赖；没有本机门户时不能声称本地导航已实现。

默认省略部署声明中的 `navigation` 字段。个人模式启用时，`modes.personal.navigation` 引用 `{"protocolVersion":"1","manifest":"tray-navigation.json"}`。注册文件不保存导航配置。

## 参考适配与隔离

将 `tools/tray_navigation.py` 和 `tools/tray-navigation.js` 复制到目标项目的 `scripts/` 目录（无外部依赖）。每个应用的发布包携带自己的声明和代码，不能加载另一 app 的可变目录，也不从 Tray 动态下载公共运行脚本。离线声明检查命令：`python3 scripts/tray_navigation.py check --config tray-navigation.json`。

启用导航的个人网关在完成原 Host、用户身份、Origin 校验后，为最多512 KiB的 HTML 加入返回链接和同源增强脚本；链接先由服务端生成，脚本未加载也能返回。API、上传、媒体、压缩/分段响应和大文档继续原有流式处理。代理 HTML 保留 Cookie、安全策略与登录流程，转换后使用 no-store，移除旧的长度/摘要并重新生成响应元数据。脚本也受相同身份边界保护。不得为接入导航放宽 CSP；严格 CSP 的应用应在自己的界面/构建中实现等效链接。

增强脚本用 Shadow DOM 隔离样式，放在业务应用挂载根外，因此 SPA 换页不会移除导航。固定高度的工作台可通过 `viewportSelectors` 声明自己的简单 class/id；仅从其可用高度减去导航实际高度，保留原内部滚动与底部操作。文档滚动应用无需该适配。

独立静态服务可执行 `python3 scripts/tray_navigation.py inject --config tray-navigation.json --html <入口HTML> --assets <静态目录>/__tray`，生成带哈希的应用自有脚本并原子替换 HTML；重复执行不产生多个按钮。该命令不读取业务数据、不重启服务、不修改网络或注册。

## 验收与回退

未启用时，发布包省略网关同目录的 `tray-navigation.json`，静态构建直接发布原应用 HTML。由旧版本迁移时，同时移除预注入的链接、脚本及为顶栏预留的高度，并更新预压缩 HTML。验收首页及直接打开的子页，确认从第一屏即可操作应用。

启用时，先离线验证固定目标、注入幂等、深链接、HEAD/GET/缓存一致性、身份拒绝、Cookie和API/大文件保持。再在手机尺寸、横屏和桌面检查可点击、无横向溢出、工作台底部可见；从应用点击确实到达 Tray，再按浏览器后退返回应用。手机尺寸模拟不等于 iPhone 真机验收。

个人入口通过各项目 `scripts/tray-update.py` 逐应用发布和回退，记录其余服务身份及入口可用性；只更新目标入口，保留旧 release。部署及浏览器验收结果单独记录，不能用协议文档代替已上线的证据。
