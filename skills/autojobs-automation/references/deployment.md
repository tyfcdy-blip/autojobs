# 部署、调度与验收

先从连接中发现当前工具schema；下列为AutoJobs 2.0起提供、2.1继续兼容的工具约定。宿主可能给工具加服务器前缀，使用实际暴露名称。没有工具/凭据时停留在已完成的本地阶段，交付任务包和待配置项，不伪造调用结果。2.1新增的外部API令牌管理不在MCP工具中，不能编造签发或编辑API令牌的工具。

## 查询并建立任务

1. `autojobs_session()`读取`user`、`access_profile`和`data_scope`；个人只读不能上传/运行，平台权限不是写脚本的必要条件。
2. `autojobs_list_devices(page,page_size)`及`autojobs_get_device(device_id)`查看执行电脑在线、worker状态、忙闲和已报告的Python环境。没有明确的可用解释器路径时询问执行电脑维护人员，不把开发电脑的Python路径当目标路径。
3. `autojobs_list_tasks(page,page_size)`结合交付记录核实是否已有任务，按total完成必要分页；名称不唯一，不能仅找到第一条同名任务就覆盖。找不到既有ID也可能是权限变化。
4. 新任务调用`autojobs_create_task(configuration=...)`；配置字段见下表。`schedule_enabled`必须为false。记录真实任务ID，上传ZIP并记录version_id、sha256。大包调用分发的`upload_task.py`，不让模型手工展开Base64。

| configuration字段 | 含义/创建时默认 |
| --- | --- |
| name、device_id、python | 任务名、真实设备UUID、执行电脑Python绝对路径；必填 |
| queue_timeout_seconds | 最大排队秒数，必填，1至31536000；到期跳过本轮 |
| timeout_seconds | 最长运行秒数，默认86400，范围1至31536000 |
| stop_grace_seconds | 停止宽限秒数，默认10，范围0至300 |
| notify_success | 默认false；用户要求成功通知才设true |
| schedule_mode | daily或cron，默认daily |
| schedule_times | daily的唯一HH:mm列表，最多24个；cron模式传[] |
| schedule_cron | 五段Cron；daily模式传空字符串 |
| schedule_enabled | 新建false，试跑通过后按用户要求开启 |
| parameters | 默认[]；`{name,kind,value}`列表，详见[脚本契约](scripts.md) |

创建人由服务端决定，不传created_by。上传后新版本成为当前版本；更新已在定时运行的任务前读取现状，按用户授权安排维护窗口/暂停后续计划，避免新版本未验证就被到点执行。暂停不结束已有运行，已排队轮次有自己的版本/参数快照。

## 环境和首次运行

同时核对执行端版本：非空任务参数需要正式版0.3.0或以上；完整任务共享环境复用需要1.1或以上。中台2.1不代表所有执行电脑也已更新，先查实际设备，不为排错自动重配旧电脑。1.1起同一任务的各版本共享环境，未变依赖应先检查，不因上传新版本就重建任务或重装全部依赖。

- `autojobs_check_environment(task_id,request_id)`提交检查；request_id使用本次操作的UUID。保留返回run_id，调用`autojobs_get_run(run_id)`直到终态。检查成功需对应轮次`state=succeeded`且环境报告可用，按报告的`ready/checks/python`诊断。
- 缺Python依赖时，在用户任务授权范围内调用`autojobs_prepare_environment(task_id,request_id)`，这是另一个操作，使用新UUID；轮询完成并重新检查。它会准备任务虚拟环境和声明的Python包，不负责安装系统Python、浏览器、驱动二进制、恢复登录或创建业务输入文件。
- `autojobs_run_task(task_id,request_id,parameters=...)`提交业务试跑。省略parameters使用已保存参数；提供时是本轮完整参数替换，不是局部覆盖，[]表示空参数，不更改后续定时配置。
- 用同一request_id重试同一run/check/prepare，避免网络重试重复执行；用户要求重新执行是新一轮，使用新UUID。创建和上传没有这个幂等键，超时先查任务/版本记录。
- 查询间隔合理（例如先2秒、再5秒），单次等待不无限阻塞。长期排队、超时或`reconciling`需要诊断，不能直接重跑可能已经写入的业务；记录当前状态与下一步。不要承诺未来自动监控已交接任务，除非另有持续执行机制。

对业务run，`get_run`中的`result`是脚本结果整体，实际业务值在`result.result`；环境check/prepare的`result`是环境报告，两种结构不同。业务成功核验`state=succeeded`、`result.status=success`、本轮run_id对应及业务数量/路径/回执。响应没有承诺顶层exit_code字段；退出码由执行端参与裁决。只看到“上传完成”或HTTP成功不代表业务完成。

## 启用定时与后续修改

`autojobs_update_task(task_id,configuration)`是完整替换，上表12字段必须全部传入。先读取最新任务，只复制这12个可写字段；不能把整个GET响应回传，也不能因省略而清空旧参数/通知。当前没有并发条件更新保护，发现别人正在编辑时先协调，不承诺原子PATCH。

- 每天9点、18点：mode=daily，times=["09:00","18:00"]，cron=""。
- 周一至周五9点：mode=cron，times=[]，cron="0 9 * * 1-5"。
- 每30分钟：mode=cron，times=[]，cron="*/30 * * * *"。

时区固定Asia/Shanghai，不发送秒字段、英文月/周或L/W/#/?。日和星期字段都不以`*`开头时按OR匹配；任一以`*`开头（包括`*/n`）时取交集。需要复杂例外日历时先确认平台能表达，不能照搬其他Cron方言。启用后重新get_task，核对schedule_enabled、表达式/时间和next_scheduled_at，并用list_tasks(schedule="enabled")核实。中台和执行电脑需持续运行，关闭Codex或网页不会取消计划。

周一至周五的Cron不处理法定节假日或周末调休。用户只说“工作日”时，先确认这里的口径，不能宣称已满足法定工作日；当前中台没有节假日日历配置。按日期输出也须确认业务日期来自数据、执行当天还是前一天，不能一律用执行当天替代业务日期。

## 通知、输出与维护

脚本通过SDK报告成功/失败，钉钉Markdown由中台格式化。成功通知默认关闭，可设notify_success=true；失败依现有中台策略。环境检查不发通知，环境准备失败可能通知。需要真实通知时核实机器人渠道；个人令牌不能配置平台机器人，可请管理员在中台完成，不能为此自动扩大令牌范围。

使用`autojobs_list_notifications`查通知记录及实际schema支持的筛选，状态sent才可写“已发送”；入队不等于送达，未配置渠道可能skipped。工具不能证明群内成员已阅读。模板脚本不自己保存Webhook或主动群发。

2.0.1起渠道可设置`offline_delay_seconds`：默认300秒，范围60至86400秒；等待期间恢复在线则取消本次离线提醒，界面离线状态不必等通知延迟。仅在用户要求且当前MCP权限允许时维护渠道，不为调试任务改全平台策略。渠道删除为`autojobs_delete_notification_channel`，须有明确删除授权；已配置通知秘密不打印或复制到项目。

结果返回截图/表格的绝对路径、数量和简短摘要，文件仍在执行电脑；现有MCP不能浏览/下载这些文件，也不自动上传为钉钉附件。不要把本地样例文件路径或ZIP路径填到执行电脑业务参数里。

取消排队用cancel_run，停止正在运行用stop_run，停止请求后仍须核验终态；两者都不暂停后续定时。删除任务须是用户要求，且平台会拒绝仍有在途轮次的任务。不要把删除、重配设备、直连数据库或服务器shell作为部署失败补偿。

2.1通过MCP发起的业务运行记录为`source=mcp`，外部HTTP发起的为`api`，网页手动和定时分别为`manual/schedule`。以服务端返回和真实工具schema为准，不假设旧服务端或工具支持任意新筛选参数。用户要外部系统调用时使用[外部API接入](external-api.md)，完成另一条真实触发/查询链路；只需HTTP触发时无需开启定时。
