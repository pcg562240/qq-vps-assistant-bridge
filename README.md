# QQ VPS Assistant Bridge

在自己的 Linux VPS 上保活腾讯官方 QQ 机器人，把**扫码本人的私聊**交给 **MUSE** 或 **OpenAI Dots**，再回到同一个 QQ 私聊。两种接法可以共用一台 VPS，但各用不同的 AppID、运行用户、队列和凭据。

**给得到了 VPS 操作权限的助理：** 把本仓库地址发给它，说「按 [AGENTS.md](AGENTS.md) 帮我在 VPS 接 QQ，目标用 MUSE／Dots」。助理执行部署、生成扫码入口，扫码后继续配置、启动、验证。仅粘贴 URL 本身不会授予 SSH、QQ 或 ChatGPT 权限；不能执行命令、没有 SSH 访问、或没有事件启动能力的助理不能自动完成整条链路。

| 目标 | QQ 到助理 | 运行要求 |
|---|---|---|
| MUSE | VPS 网关 → SQLite → 受限 SSH → MUSE 回复任务 | MUSE 能访问已核验的 VPS SSH，并配置定时任务；能唤醒任务的平台可加长轮询 watcher |
| Dots | VPS 网关 → 私有 MCP → OpenAI Secure MCP Tunnel 与事件 → 当前 Dot | 对应的 OpenAI 组织和 ChatGPT 工作区可使用同一个 Tunnel，且能安装私有 MCP 和订阅事件 |

## 快速开始

在 VPS 上安装 Git、OpenSSH、Python 3.11+、对应的 Python venv 包和 systemd。Dots 另需 Node.js 24.15～24.x、npm 和 [官方 tunnel-client](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels)。请先核验 SSH 主机指纹和 VPS 剩余资源；本项目不改 SSH daemon、Nginx、防火墙，也不开放新的公网端口。

```bash
git clone https://github.com/pcg562240/qq-vps-assistant-bridge.git
cd qq-vps-assistant-bridge
./qqvps help

# 二选一。NAME 是本实例独立名字。
sudo ./qqvps install my-muse muse
sudo ./qqvps pair my-muse --confirm-owner-scan

# Dots 例子：两个不同且未被占用的本地端口。
sudo ./qqvps install my-dot dot 18787 18789
sudo ./qqvps pair my-dot --confirm-owner-scan EXISTING_APP_ID
```

**二维码只给本人看，过期就不用。** MUSE 配对输出 `qr_file`，助理应把这张 PNG 通过私聊交付，配对命令继续等扫码。Dots 由上游官方扫码脚本输出扫码信息；不知道 AppID 时可省略它，但扫码后要在 QQ 确认选择的原应用，再在 SSH 会话输入 `confirm-existing-app`。二维码、临时绑定数据和凭据不进 Git、工单或群聊。

接着按所选指南完成助理端：

- [MUSE：SSH、每分钟兜底、watcher、验收与回滚](docs/muse.md)
- [Dots：私有 Tunnel、应用和事件订阅、验收与回滚](docs/dots.md)

## QQ 图文与微信独立部署

- **MUSE QQ**：[打开本人图文模式](docs/muse.md#qq-图文仅绑定本人-c2c)，每条 QQ 消息最多 4 张 PNG/JPEG 预览，与文字一起作答；默认关闭读图。
- **Dots QQ**：[使用固定上游提供的图片与附件能力](docs/dots.md#qq-图片与附件)，限制不同，不修改已安装的插件。
- **MUSE 微信**：[在 VPS 独立部署](docs/wechat.md)，重新扫码、验证本人、受限 SSH 和文字/图片/小文件收取；支持给已绑定本人主动推送文字，不改现有 QQ。

## 当前版本的验证范围

已验证两种架构可以在一台 VPS 上独立运行，分别完成真实 QQ 私聊的收发；**这个公开安装器**是重新整理的通用封装。仓库测试使用假二维码、假消息及本地隔离 SQLite，不会扫码、不连腾讯网关、不发真实 QQ。全新机器上的首次真实扫码、平台订阅续期和系统重启，需要按指南由部署者验收，不把通过离线测试写成生产成功。

QQ 或 OpenAI 平台不可用时不要反复登录、重复生成二维码或自动重发结果不明的消息。没有取得发送成功回执的记录需要人工核对。

## 来源与许可

安装器 / 文档按 [MIT](LICENSE) 发布。安装时固定并核验以下上游提交，不把私用代码、记录或依赖的许可改为本项目许可：

- [pcg562240/qq-bot-muse-bridge](https://github.com/pcg562240/qq-bot-muse-bridge) 的腾讯网关 daemon 与 SQLite 队列。MUSE 部署额外加上仅本人过滤、只读长轮询和生成前认领。
- [Arcueid77/dot-qq-bridge](https://github.com/Arcueid77/dot-qq-bridge) 的公开 Dots 驱动，保留其第三方声明。它的新部署使用 `qq.message.created`；不要把它接到订阅事件名为 `qq.message` 的旧生产插件上。
- [腾讯官方机器人 SDK](https://github.com/tencent-connect/qqbot-agent-sdk) 与 [OpenAI Secure MCP Tunnel](https://developers.openai.com/api/docs/guides/secure-mcp-tunnels)。
