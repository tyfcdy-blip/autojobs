# AutoJobs 2.1 平台接口（保留执行端v0.3协议兼容）

外部HTTP接入见[完整接口使用说明](../../docs/runbooks/external-api.md)。本版新增`/api/api-tokens`浏览器管理及`/api/open/v1`Bearer专用入口，API令牌与MCP/设备/网页登录用途隔离。API令牌支持已签发后编辑任务白名单/权限/名称/范围，省略expires_in_days保持原期限；scopes必须含runs:read，按需含runs:execute。每令牌白名单最多500，账号权限作为上限，撤销及账号变更立即校验。

`POST /api/open/v1/tasks/{task_id}/runs`沿用RunInput与TaskParameter[]，202返回run_id等，request_id按令牌隔离幂等；已受理旧请求重试不创建新轮。GET `/runs/{run_id}`及`/runs/{run_id}/result`仅查询本令牌运行，移除白名单仍可读取历史。result未完成202、终态200，返回原ScriptOutcome并脱敏，不返回logs/完整参数/配置。status_url/result_url是相对API根地址的路径，不相对站点根，部署前缀由调用方配置API根保留。默认120次/分钟与20个未完成轮次上限。

运行来源新增api/mcp，原manual/schedule保留；`GET /api/runs?source=api`支持四来源过滤，run_view新增api_token_id/external_request_id/api_token_name/requested_by_username（旧运行null）。来源服务端判定，历史manual不追溯伪改。迁移0005新增API表/Run关联与AuditEvent.details，保留旧列；令牌授权变更同事务记录before/after/added_task_ids/removed_task_ids且不记原文或摘要。存在API令牌或新API/MCP运行时拒绝破坏性降级；不能直接使用2.0.1升级包部署2.1。

通知渠道新增 `offline_delay_seconds`：整数秒60至86400。创建省略默认300；更新省略保留旧策略；存量密文没有字段时默认300。GET/POST/PUT渠道响应包含该字段。通知发送及重试前检查对应失联事件仍有效；仅掉线引起的待核实通知延迟，在线执行端报告的待核实仍按原规则通知。

`DELETE /api/notifications/channels/{channel_id}` 返回 `{id,deleted:true}`，需要现有平台通知管理写权限，网页登录需Origin/CSRF。不存在返回404；通知历史保留、channel_id置null，pending/sending静默，渠道密文删除并审计；不撤回已送达消息。MCP新增 `autojobs_delete_notification_channel`，沿用`notifications:manage`作用域；创建/更新工具支持同名延迟参数。

所有路径以 `/api` 开头。浏览器 JSON 写入沿用 Cookie、Origin 和 X-CSRF-Token。设备沿用 Bearer。错误沿用 `{error:{code,message}}`。时间 ISO UTC，显示/计划 Asia/Shanghai。列表 `{items,total,page,page_size}`，page从1、page_size默认20最大100。

## MCP 令牌与远程入口

- 浏览器账号 `GET /mcp-tokens` 分页查询：成员仅本人，管理员全部。`POST /mcp-tokens` 输入 `{name:string(1..80),profile:readonly|operator|admin=operator,expires_in_days:int(1..365)=90,data_scope?:personal|platform}`，201返回 `{token,record}`，完整token仅此响应显示。
- `POST /mcp-tokens/{id}/revoke {}` 返回record；撤销幂等，未知或无权UUID404。record包含id/name/prefix/profile/scopes/data_scope/created_by/created_by_username/created_at/expires_at/revoked_at/last_used_at，不返回摘要或完整令牌。仍使用Cookie/CSRF；MCP不能管理令牌。
- `/mcp/` 是标准Streamable HTTP入口，严格Bearer MCP令牌，不使用浏览器Cookie。工具、权限、上传、部署子路径及事务边界见 [2.0架构](../../docs/architecture/mcp-v2.md)。完整外部地址为`<中台基址>/api/mcp/`；令牌不能调用执行端API，也不能替代其它REST路由的Cookie认证。
- profile操作权限与data_scope同时限制：operator固定personal，维护本账号通过网页/任意令牌创建的任务；admin固定platform且仅管理员账号可签发；readonly默认personal，管理员可指定platform。账号创建人为服务端身份，管理员个人令牌同样不能访问他人任务。成员不能签发admin或platform范围令牌。接口记录按任务归属过滤，详情不可通过猜ID绕过。

## 账号管理与归属

- `/auth/login`、`/auth/session`返回真实`user.role=admin|member`。已有账号迁移为admin；停用账号不能登录，凭据查询实时检查启用状态。
- `GET /accounts`：平台管理员分页查询，返回`{items,total,page,page_size}`。账号记录`{id,username,role,is_active,created_at}`，无密码/摘要。
- `POST /accounts {username,password,role=member}`：201；用户名3–32字符、小写字母开头，后续字母/数字/下划线/点/短横线；密码12–128字符。重名409，非法/未知字段422。
- `PUT /accounts/{id} {role:admin|member,is_active:boolean}`、`POST /accounts/{id}/reset-password {password}`：返回账号记录；不支持删除、改名或MCP调用。禁用、角色变更和密码重置撤销所有会话及令牌，任务/定时保留；禁止自停用/自降权及失去最后可用管理员。
- 任务响应增加`created_by`、`created_by_username`（历史未知可null），输入不接受此字段。任务/版本、运行/环境、停止/取消、通知记录、列表分页/计数及任务统计统一按归属控制；个人可读共享设备基本状态，但隐藏他人活动详情。全局通知配置及设备配对/撤销需平台范围。
- 0004迁移仅可信创建审计回填归属，不明保留null由管理员管理；旧operator/readonly范围收窄为personal。权限/账号变化涉及DB和回退门禁，详见[账号与令牌手册](../../docs/runbooks/accounts-and-tokens.md)。

## 任务与版本

- GET /tasks；GET /tasks/{id}；POST /tasks（201）；PUT /tasks/{id}。列表支持 `schedule=all|configured|enabled|paused`，默认 all；configured 为已配置时间，enabled/paused 为其中已开启/已暂停。先筛选再计数和分页，排除已删除任务。Cron 非空也属于已配置定时。
- 创建/更新完整字段：`name:string(1..80), device_id:UUID, python:Windows绝对python.exe路径, queue_timeout_seconds:number(1..31536000), timeout_seconds:number(默认86400), stop_grace_seconds:number(默认10,0..300), notify_success:boolean=false, schedule_times:string[]=[], schedule_enabled:boolean=false`。时间为唯一 HH:mm，每日最多24个。更新不改变在途快照。DELETE /tasks/{id} 返回204；仅隐藏任务并停用定时，保留版本与历史。存在queued/starting/running/stopping/reconciling时返回409 TASK_HAS_ACTIVE_RUNS，未知ID为404，重复删除204。使用相同管理员Cookie/Origin/CSRF，Content-Type application/json。没有删除真实历史的接口。
- 定时扩展：`schedule_mode: daily|cron = daily`，`schedule_cron: string = ""`（最多160字符）。五段 Cron 为分/时/日/月/周，数字、星号、列表、区间、步长，周日0或7。日/周任一字段以`*`开头（含`*/n`）时AND，否则OR，与cronie的星号标记语义一致。仅支持上海时区；不支持秒、英文别名、L/W/#/?。Cron模式需非空表达式并清空schedule_times，每日模式需清空schedule_cron；非法组合为422 INVALID_SCHEDULE（字段校验错误仍沿用VALIDATION_ERROR）。旧客户端省略扩展字段时保留已有值，再检查组合有效性。
- 创建/更新另支持 `parameters:TaskParameter[]=[]`。TaskParameter 为 `{name,kind,value}`；name 为至多64字符ASCII标识符；kind 为 `string|number|boolean|input_file|input_directory|output_file|output_directory`；value 严格匹配类型，number须有限，整数（含整值float）限±9007199254740991，文本至多2048字符。列表最多64项，名称唯一，UTF-8 JSON总大小最多32KiB。路径须为执行电脑上的普通 Windows 绝对路径，允许普通UNC共享，禁止设备路径、ADS、保留名、向上跳转和控制字符。通用参数不用于凭据，参数保存在任务及历史运行中。
- Task响应：以上字段加 `id, device_name, created_at, updated_at, current_version:Version|null, environment:object|null, next_scheduled_at:ISO|null`。旧记录缺参数时返回 `parameters:[]`。参数和代码版本变化保留prepared_python与任务环境绑定，仅报告标为stale。电脑或基础Python变化解除绑定。迟到报告按版本、设备、Python、参数和运行顺序核对，不能覆盖新报告；成功准备可保留同任务绑定，需按当前版本复检。
- 更新任务时省略parameters会保留已保存参数，兼容尚未支持该字段的客户端；显式传`[]`才清空。创建任务时省略仍为`[]`。
- POST /tasks/{id}/versions?filename=example.py，原始二进制body，Content-Type application/octet-stream（.py）或application/zip（.zip），201返回Version。ZIP根目录autojobs.json包含protocol_version/entrypoint/requirements/required_files/browser_executable；.py自动生成无依赖manifest。版本响应`{id,task_id,filename,sha256,size_bytes,manifest,created_at}`。GET /tasks/{id}/versions分页。20MiB压缩上限，100MiB解压，1000文件。
- POST /tasks/{id}/runs `{request_id:UUID, parameters?:TaskParameter[]}` 201返回Run；手动运行也排队。省略（或null）用任务默认；传入数组是完整本轮副本，`[]` 为本轮清空，不修改默认。相同request_id重试复用原运行；改变显式覆盖内容返回409 REQUEST_CONFLICT。任务默认后来改变不影响原请求或已排队快照。
- POST /tasks/{id}/environment/check 或 /prepare，仅 `{request_id:UUID}`，禁止传 parameters；检查及准备使用任务默认参数。prepare按任务/基础Python复用受管venv，初次才创建，只安装缺失/不匹配依赖，不原地改用户指定Python；该能力需agent 1.1.0。旧端仍可按旧模式准备，完整复用需同步升级。
- 有参数的任务可以保存到旧设备，但提交运行/环境操作要求执行端至少0.3.0，否则409 AGENT_UPGRADE_REQUIRED。定时遇到旧端将本轮记failed并继续其他任务；已超过排队时限仍记missed。排队后降级在派发时复查，未授权运行明确失败；已授权运行保持占位等待真实结果，不因版本变化推定结束。

## 运行

- GET /runs（可选task_id, state, operation=run|check|prepare）；GET /runs/{id}；POST /runs/{id}/cancel `{}`；POST /runs/{id}/stop `{}`。
- Run响应`{id,task_id,task_name,device_id,version_id,operation,state,source,requested_at,scheduled_for,queue_deadline_at,started_at,finished_at,stop_requested,message,error_code,result,logs,parameters}`。parameters为本轮冻结的有效参数；历史缺字段返回空数组。
- state：queued,starting,running,stopping,reconciling,succeeded,failed,queue_expired,cancelled,stopped,timed_out,missed。source manual|schedule。失败不自动重跑。取消只对尚未授权运行；停止要求实际回执。logs最多32768字符尾部；结果最大1MiB，须脚本脱敏。
- GET /task-overview -> `{tasks_total, schedules_enabled, runs_queued, runs_active, runs_succeeded, runs_failed}`。

## 通知

- GET /notifications/channels -> `{items:[Channel]}`；POST /notifications/channels；PUT /notifications/channels/{id}。
- 输入`{name:string,webhook:string,secret:string|null,enabled:boolean}`；编辑webhook/secret省略表示保留，secret空字符串清除。只接受https://oapi.dingtalk.com/robot/send?access_token=...，不跟随重定向。
- Channel响应`{id,name,enabled,webhook_configured,secret_configured,created_at}`，不回传秘密。
- POST /notifications/channels/{id}/test `{}` 创建发送记录，返回`{id,state}`；不在API线程直接发送。
- GET /notifications?page=1&page_size=20 ->分页记录`{id,channel_id,run_id,kind,state,attempts,message,last_error,created_at,sent_at,next_attempt_at}`；state pending|sending|sent|failed|suppressed；suppressed表示历史检查通知按策略停止投递，sent_at/next_attempt_at在响应中为null，不增加投递尝试。未配置机器人时保留unconfigured记录，配置后新告警开始投递，不悄悄补发所有历史。

业务运行仍按原策略通知；check全部结果不生成通知，发送器也会抑制升级前排队的check通知。prepare成功不通知，prepare异常与设备离线仍通知。钉钉POST使用msgtype=markdown，内容经脱敏、转义和UTF-8字节限制，仍校验errcode=0并有限重试。

## 执行端冻结协议

- GET /agent/commands -> `{command:null|{run_id,task_id,operation,version_id,package_sha256,python,queue_deadline_at,timeout_seconds,stop_grace_seconds,manifest}}`。重复领取返回同一轮；run_id即命令唯一标识。
- 仅有非空参数的命令增加 `parameters:TaskParameter[]`，要求agent>=0.3.0；无参命令完全省略该字段，兼容0.2端的严格未知字段校验。参数独立于不可变包manifest，wire protocol_version仍为0.1；共享Python包版本为0.2.0。输入/输出路径由执行端当前用户检查，输出目录/输出文件父目录需已存在；中台不读取管理员浏览器所在电脑的业务文件。
- GET /agent/packages/{version_id} -> ZIP，仅任务绑定或该设备历史运行快照有权下载。
- POST /agent/runs/{run_id}/authorize `{}` -> `{authorized:boolean,stop_requested:boolean,expires_at:ISO|null}`。授权有效期30秒；首次授权必须在队列截止前，授权后禁止仅凭过期释放占用。
- GET /agent/runs/{run_id} -> `{state,stop_requested}`。
- POST /agent/runs/{run_id}/events `{sequence:positive int,state,detail:{message,error_code,exit_code,result,started_at,finished_at,process_exited:boolean},logs:string}` -> `{accepted_sequence}`。detail可省略未适用字段。sequence使用本机持久Journal序号，同轮递增允许有间隙。重复事件必须内容一致；晚到旧事件不倒退状态。终态必须process_exited=true，无结果不伪装成功；未启动失败也明确true。
- 环境操作同一队列、同一授权、同一账本，终态result保存环境检查/准备报告。prepare成功result必须包含`python`字符串(准备后的解释器路径)，后续业务run使用该版本已准备环境。

## 测试追踪

后端覆盖：任务字段/快照、ZIP路径穿越、管理员/设备越权、重复提交、双领取/取消授权竞争、终态去重、失联不释放、计划暂停/跨时点漏跑、环境结果绑定、通知签名/错误/重试上限、迁移保留账号和回滚。真实PostgreSQL随机schema，外部钉钉使用stub，无真实群发送。
