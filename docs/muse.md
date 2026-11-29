# MUSE 接入

1. 用 `qqvps install NAME muse` 装独立实例，默认是沙箱；仅在确认腾讯正式环境可用时用 `--production`。执行 `pair` 后，让主人选对 QQ 机器人并扫码。由助理只取 JSON 返回的 `qr_file`，不要读取或发送同目录的绑定文件。
2. 让 MUSE 在持久私有目录创建一把独立 Ed25519 密钥，不带走私钥。把**公钥文件**交给 VPS 管理员执行 `sudo ./qqvps add-worker NAME PUBLIC_KEY_FILE`。按输出的用户 `qp-NAME` 配 SSH。主机指纹应在可信管理渠道上提前核验并写入持久 `known_hosts`；选择 MUSE 实际可用的出站网络。账号只能使用四条队列命令，不给 shell、转发或 VPS 管理权限。
3. 旧桥停止、没有在途或结果不明的发送后，运行 `sudo ./qqvps start NAME --confirm-old-consumer-stopped`。有状态需要迁移时先做一致性备份，本安装器不会复制旧库或自动重放。
4. 每分钟任务先从 `list_pending` 读取、再按下面的认领接口生成。实际用一条 QQ 测试，晚上不必为了验证重启整台 VPS。

## 受限 SSH 协议

沿用一把专用密钥与严格主机校验，非交互命令用 `ssh -T`；每次以 JSON 标准输入提交，写完 EOF。不要在命令参数、日志或提示里记录正文或 token。

| 命令 | 输入 | 关键输出 |
|---|---|---|
| `list_pending` | 无 | 本人待回复数组，最多 20 行 |
| `wait_pending` | 可选 `{"ignore_ids":[]}`，最多 16 个 | 约 10 秒空等后 `timeout`，或 `ready` 以及 ID 和入库时间，不含正文 |
| `claim_reply` | `{"msg_id":"…"}` | `acquired` 和 120 秒 token，或 `busy`、`not_pending` |
| `finish_reply` | `{"msg_id":"…","token":"…","text":"…"}` | `enqueued`／`duplicate`；67 冲突、68 认领丢失或过期 |

**只有 `acquired` 才生成。** 如果提交回执丢失，可以在业务任务窗口内用相同 token、相同正文重试一次，不重新生成；已经提交的同一请求会返回相同入队编号。过期旧任务首次提交会被拒绝。认领在生成前，实际发送仍由一个 QQ daemon 处理。网络不明发送不会自动补发。

支持 MUSE hook 又确实能唤醒回复任务时，再加一个只读 watcher：约 12 秒一轮，使用本地互斥防重叠，SSH 中断时退避后恢复。先用只观察模式测入库、通知、任务启动的时间；切换后 watcher 和每分钟兜底**共用同一个生成前认领逻辑**。定时任务如果先认领就完成，本轮 watcher 不再生成。12 秒等候不是回复时限；生成和发送还有延迟。没有可用 hook 可只保留每分钟任务。

## 验收与回滚

- 只观察时真实 QQ 回一次；然后 watcher 打开后用另一个普通消息确认只回一次。
- 暂停 watcher，仅由每分钟任务接住新消息；不要测试通过后忘记恢复 watcher。若认领后中断，等 120 秒租期结束再由下一个周期接手。
- Watcher 不稳定：停它，继续每分钟任务。需要停全桥：先暂停生产者并等在途完成，再 `sudo ./qqvps stop NAME`，它不删除文件。出现 `qq_send_needs_check` 先核对，不直接重发。VPS 重启后的验证单独安排。

## QQ 图文（仅绑定本人 C2C）

无需前缀。一条 QQ 消息内最多取 4 张有序 PNG/JPEG 预览，每张原图输入上限 20,000,000 字节，并有像素和解码限制。MUSE 看真实 JPEG 预览后回一条文字；不提供回传原图、群聊或主动消息。手机分开点发送产生的独立消息，不保证自动合并。

1. 先让原 MUSE watcher 和轮询（如有）支持相同的图文流程，备份定义，不增加另一份消费任务。新版安装默认关闭取图。已安装旧版不要覆盖运行中文件，本版本不含原地自动升级。
2. VPS 执行 sudo ./qqvps vision NAME on。只对 acquired 的消息调用受限 SSH 命令 read_reply_images，stdin 为 {"msg_id":"…","token":"…"}。ok 返回 images（index 从 1 计、mime_type、Base64 data）、image_count 和 images_omitted。实际把图像输入模型，缺图说明、不能猜；image_count=0 或 not_enabled 走原文字流程；lease_lost 不再写回。
3. 合并生成一条并沿用 finish_reply 和原去重逻辑。先测文字，再发两张非敏感图加问题，核对模型答对、手机只收到一次。停用运行 sudo ./qqvps vision NAME off；不用重启。
4. MUSE 微信与 QQ 可独立部署，见[微信 VPS 接入](wechat.md)。
