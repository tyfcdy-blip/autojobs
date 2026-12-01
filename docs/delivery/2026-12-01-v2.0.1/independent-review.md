# 2.0.1 独立复核

日期：2026-12-01。模式：独立审查；等级L3。只读复核实现与用例，未修改业务源码、生产配置或数据库；只写本报告与独立执行测试证据。基准为现有codex/v2.0未提交工作区，完整差异及历史2.0改动未回退。

## 审查范围与结论

审查notification渠道策略保存/返回、延迟与恢复核验、control掉线通知、渠道删除和历史外键、共享/独占事务锁、API权限/CSRF、MCP工具与scope映射、前端表单及删除确认。本审查者未实施上述代码。

**当前本地专项复核有条件通过，未发现未关闭P0/P1。** 专项独立测试通过；主线全量回归、类型/构建及生产发布状态以最终报告为准，不能以本报告冒充生产已部署。

## 已发现问题及关闭证据

1. P1（已关闭）：初稿对所有`reconciling`通知执行掉线静默规则，执行端在在线状态报告进程待核实时也会被静默。`dispatch.update`可真实产生这类事件。实现已把control明确掉线时的通知标记为`offline-run`并传入对应last_seen，发送端只对该类及`device_offline`实施等待；普通run事件仍按原行为发送。独立测试`test_offline_run_reconciling_delayed_but_online_reconciling_immediate`通过。
2. 测试前置问题（已关闭）：首次独立执行新后端测试，删除权限用例省略JSON Content-Type，先触发既有中间件415，未到预期CSRF403。修正请求前置后原断言保留，独立复验全部通过。失败证据保留`review-notifications.xml`（23通过、1失败），未删测降断言。
3. 跨端输入问题（已关闭）：后端/MCP允许整秒但前端初稿只允许整分钟，61秒配置无法原样编辑。前端现允许分钟显示但精确到整秒并容忍数值换算浮点误差；13项独立组件测试通过。
4. MCP映射已核对：新增DELETE映射到`notifications:manage`，实际只读/维护令牌拒绝，平台管理员成功，成员网页拒绝，个人范围仍由现有服务鉴权限制。

## 代码与并发核对

- 原渠道加密负载缺字段时默认300秒；省略更新保持原值。策略保存到原负载且保留未知字段，不新增数据库结构，不返回Webhook/密钥。输入严格整数60至86400。
- 离线事件采用最后心跳时间匹配，同次断线延迟至阈值，重连后旧事件失效；重试仍查状态，不使用单纯延时队列替代恢复确认。线上状态判定与任务安全状态不为等待提醒而放宽。
- 删除在平台写鉴权与CSRF之后执行；同事务终止pending/sending、清空该渠道历史外键、删除凭据及记审计。sent记录保持。删除成功后其他渠道不受影响。
- 发送/入队持共享事务advisory锁，保存/删除持独占锁；send不持Device写锁做HTTP，未发现notice→Device反向写锁死锁。真实并发测试覆盖发送已在途时删除等待、历史送达回执保留，以及在发送HTTP尚未返回时新通知可完成入队。offline-run还核验运行当前仍为reconciling，终态更新后旧待核实通知静默，设备本身仍失联的告警独立保留。锁等待受现有PG 5秒超时限制，SQL异常由既有API转脱敏503；不能承诺任何删除都立即成功。
- UI有确认/取消、请求中防重复、失败留弹窗、成功更新并刷新、卸载取消请求和无权限隐藏。后端鉴权不依赖前端隐藏。

## 本审查者实际执行

使用独占测试PostgreSQL连接，连接串仅从忽略目录注入，未打印秘密。HTTP transport仅模拟钉钉外部接收端，真实业务数据库、事务、API、权限和MCP处理均执行；前端组件的HTTP为Mock边界。

```powershell
$env:PYTHONUTF8='1'
$env:AUTOJOBS_TEST_DATABASE_URL=(Get-Content data/tmp/v201/database.json -Raw | ConvertFrom-Json).url
uv run --project apps/backend --frozen pytest apps/backend/tests/test_notifications_v201.py apps/backend/tests/test_notifications_v11.py -q --tb=short -p no:cacheprovider --junitxml=docs/delivery/2026-12-01-v2.0.1/review-notifications-final.xml
uv run --project apps/mcp --frozen pytest apps/mcp/tests/test_tools.py -q -p no:cacheprovider --junitxml=docs/delivery/2026-12-01-v2.0.1/review-mcp.xml
pnpm --dir apps/frontend test -- --run tests/notifications-v201.test.ts
```

最终分别：31通过/0失败/0跳过（14.67秒，退出0）；53通过/0失败/0跳过（3.06秒，退出0）；13通过/0失败/0跳过（1文件，退出0）。这些专项复验与主线全量有重叠，不重复累计。

## 保留边界

- 心跳状态的发送前读取与外部HTTP无法构成跨系统原子事务；若刚检查离线后网络恰好恢复，已经发出的消息不能撤回。未测试真实钉钉群送达。
- 历史2.0的`reconciling`通知未记录掉线专属标记，不能安全等同新`offline-run`；既有`device_offline`通知可核验，新版产生的掉线待核实通知有明确标记。
- 共享锁让发送与入队并行；保存或删除等独占操作遇到长在途HTTP可能超时返503，可刷新重试，不会为成功而绕过锁或删除历史。
- 生产2.0→2.0.1升级包、现场运行、人工验收、人工代码评审和CI未由本次专项审查验证。

质量状态：独立专项代码/用例复核通过；独立自动化已执行；人工验证未执行；CI未执行；开发最终确认和允许生产发布由主线记录，不由本报告推定。

Codex自检通过不等于开发自测确认、人工代码评审、CI验证或发布审批通过。


## 最终主线证据核证补充

本节为主线执行结果的独立实读核证，不称为本审查者重跑全量。已实际读取四份JUnit：`backend-tests.xml` 265测试/0失败/0错误/0跳过（JUnit132.566秒）；`backend-notification-targeted.xml` 19/0/0/0（10.068秒）；`mcp-tests.xml` 105/0/0/0；`compatibility-tests.xml` 49/0/0/0。`frontend-tests.log`真实日志显示15文件、175项通过。

主线全量收集后增加终态失效检查和对应1项新测试，最终19项专项覆盖18项重复与1项新增；本审查者另按最终源码执行的31项通知/旧v11测试同样包含该终态用例并通过。后端去重为266，联合105 MCP、175前端、49兼容为595通过；不是把全部专项和独立重复用例再次相加。

实读`container-build.json`记录server/MCP版本均为2.0.1，并独立对其中51份Python源码SHA256逐一与当前工作区核对，全部一致，核证命令退出0。本项是对主线镜像取证记录和当前源文件的核对，不冒充本审查者重新构建或重新提取镜像。主线记录的Ruff、Mypy与前端/镜像构建退出0以主线完整命令和交付记录为据。

最终结论仍为本地开发技术门禁**有条件通过**：新功能及原回归已有上述实际证据，无已知未关闭P0/P1；当前不是生产发布就绪结论。未进行正式2.0→2.0.1升级压缩包及生产发布/恢复验证，未部署生产、未发真实群通知，人工验收、人工代码评审和CI均未执行。生产版本及现场配置需要在准备正式升级包时再核实。
