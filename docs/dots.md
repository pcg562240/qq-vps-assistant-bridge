# OpenAI Dots 接入

此模式对接你已经在用的 Dot，不另外调用模型 API 来冒充它。选择新建的专用私有应用，**不要替换**仍在工作的旧应用。首次扫码、平台授权、终端输入密钥和真消息验收需要用户参与。

1. 按 [README](../README.md) 安装 Node 24.15～24.x、官方 tunnel-client 并用 `qqvps install NAME dot QQ_PORT ROUTER_PORT` 装隔离实例。两个不同端口只监听 `127.0.0.1`，不要通过 Nginx 或 Docker 公开。
2. 用 `pair` 调起固定版本上游的正式扫码程序。用手机 QQ 扫码并核对原机器人；没有提供 AppID 时，等待终端提示，再由本人确认已选原应用。
3. 在 [OpenAI Platform 的隧道设置](https://platform.openai.com/settings/organization/tunnels) 创建独立隧道，只关联经核验的当前 API 组织与目标 ChatGPT 工作区。核对登录账号，不把私聊关联到选单里的陌生工作区。组织权限 **Tunnels Read + Use**；为运行单独建 Restricted Key，只勾 Tunnels 的 Read/Use，不用 Manage、模型权限或管理员密钥。
4. 验证平台的回调主机（必要时先在目标产品确认回调来源，再填写精确主机名，不填未经验证的域名或通配符）。在自己的 VPS 终端运行：

   ```bash
   sudo ./qqvps dot-tunnel NAME TUNNEL_ID ORG_ID VERIFIED_CALLBACK_HOST
   sudo ./qqvps start NAME --confirm-old-consumer-stopped
   ```

   新密钥只粘贴到不回显的提示，不进聊天。命令写入本地私有配置，启动后由 systemd 管理。
5. 在当前 ChatGPT 工作区创建私有 MCP 应用，连接类型选 **Tunnel** 并选择刚才那个 ID。核对项目名称、只转发本人私聊。以实际可见事件 `qq.message.created` 建立**一个**主人私聊订阅（当前上游参数为 `{"conversation":"owner"}`）。回调签名验证和订阅有效后，才把网关视为可用。所用工作区没有私有应用或事件功能时，安装器不能让这个 Dot 自动回复，不要绕过权限。
6. 看一次 `qqvps status NAME`，再从 QQ 发一条测试。必须同时验证：Tunnel 有成功轮询，主人订阅有效，实际 QQ 消息唤醒的是当前 Dot，手机只收到一条。后续复查订阅有没有按平台的 `refreshBefore` 续期。可对照 [公开 Dots 驱动部署说明](https://github.com/Arcueid77/dot-qq-bridge/blob/1644cea97def6a27acc2085e008c8284dbd47d44/docs/deployment.md)。

连接出问题时不要重发已进入结果不明状态的消息。回滚先暂停本次新增的订阅，确认回复已停，再 `qqvps stop NAME`；保留原来的绑定和数据库，不删旧生产桥的任何文件。

## QQ 图片与附件

固定的 Dots 上游提供 get_qq_attachment 和 reply_qq_media，见[上游同版本说明](https://github.com/Arcueid77/dot-qq-bridge/blob/1644cea97def6a27acc2085e008c8284dbd47d44/docs/configuration.md)。公共安装沿用上游实现，附件上限请按上游 5 MiB 说明，不套用 MUSE 或个人定制实例的 20 MB。部署后刷新并核对工具目录，在本人私聊发两张小图加问题，按顺序取图后只回复一次。本公开安装器未做全新机器的真号图文验收。不同事件名的旧生产插件不能直接混换。
