# 2.0.1 后端与 MCP 实现和验证

模式：全过程开发，等级L3（通知外部调用与渠道删除事务并发），日期2026-12-01。保留现有2.0未提交差异，不操作生产、不修改schema、不创建真实通知。

## 实现

- `ChannelInput.offline_delay_seconds`：strict整数60..86400，省略/None更新保留，旧配置默认300。放入原机器人加密JSON，原webhook/secret及未知元数据保留；API公开视图只暴露policy，不暴露秘密。
- `control.py`在线/调度安全阈值不变；因掉线转入reconciling时使用`offline-run`事件及同一离线时点。Agent在线产生的reconciling继续原通知行为。
- `send_one`在发送及每次重试前核验原设备/原心跳轮次、撤销状态、运行状态和持续掉线期限；未到期限延后next_attempt，不计发送次数。恢复、旧轮次、撤销或运行已有结论的待核实提醒静默。旧device_offline事件也按新policy处理。
- DELETE渠道复用WritePlatformAdmin、CSRF及MCP通知管理scope；同事务静默pending/sending，解除通知外键、删除机器人密文、保留历史回执并记录audit。不存在返回404。
- 通知入队/测试/发送先取PG事务shared advisory lock；保存/删除exclusive。同类发送和入队可并行。删除等待已进入网络投递的事务结束，不能撤回已经发出的HTTP；返回成功后不再给该渠道发新通知。发送不加Device行锁，不倒置control的Device→Run顺序。
- 保存/删除可能等待在途HTTP，仍受原数据库5秒lock_timeout及原全局脱敏错误处理限制；超时不删除数据，操作者可稍后重试。未修改全局超时，不宣称外部请求可中途撤回。
- MCP增加autojobs_delete_notification_channel（26工具），create/update透传可选严格整数policy，所有权限由原后端授权边界处理。

## 验证

专用PG URL由忽略目录data/tmp/v201/database.json注入AUTOJOBS_TEST_DATABASE_URL；不输出连接串。使用真实PG、业务服务、MCP协议，仅钉钉网络MockTransport。最终命令：

```powershell
$env:PYTHONUTF8='1'
$env:AUTOJOBS_TEST_DATABASE_URL=(Get-Content data/tmp/v201/database.json -Raw | ConvertFrom-Json).url
uv run --project apps/backend --frozen pytest apps/backend/tests/test_notifications_v201.py -q --tb=short --junitxml=docs/delivery/2026-12-01-v2.0.1/backend-notification-targeted.xml
uv run --project apps/mcp --frozen pytest apps/mcp/tests/test_tools.py -q --tb=short
uv run --project apps/backend --frozen mypy apps/backend/src
uv run --project apps/mcp --frozen mypy apps/mcp/src
```

最终新通知19通过/0失败/0跳过，10.06秒，退出0；MCP工具53通过，退出0；backend42、MCP9源码Mypy退出0；限定修改文件Ruff及diffcheck退出0。主线负责冻结后完整回归和最终发布包。

覆盖：旧加密payload默认、更新省略保留、非法值、短暂掉线恢复、阈值边界、长掉线只发一次、失败重试前恢复、撤销、新一轮心跳替换旧epoch、掉线reconciling延迟、在线reconciling即时、已完成运行旧提醒静默、CSRF、成员/readonly/operator拒绝、admin MCP删除、缺失渠道、历史记录保留。真实PG并发证明发送HTTP挂起期间另一事务入队能提交，删除事务等待发送提交后才移除渠道，历史sent不丢失。

初轮测试前置错误已修复：DELETE没带JSON被边界415先拦截，改为现有协议json={}后验证CSRF403；MCP工具scope错误在HTTP200的isError信封返回，改为验证真实协议错误与渠道未删，不把HTTP200误判越权。旧回归更新精确decode期望含300policy，并增加到期前无网络/attempt0和满300秒原sent断言，未删除旧断言。

范围内无未关闭P0/P1。人工、CI、真实钉钉、生产部署未验证。Codex自检不等于开发最终确认、人工代码评审、CI验证或发布审批。
