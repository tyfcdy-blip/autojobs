# 账号任务归属工作包验证

模式：全过程开发；等级L3，涉及账号数据权限。基准为主线`codex/v2.0`当前未提交实现。本工作包只写资源访问相关模块和新增测试，不迁移本地public，不访问生产，不提交或推送。账号角色、令牌鉴权、数据库迁移及前端由其他工作包负责。

## 实现与边界

- `services/access.py`统一Actor身份与SQL范围。管理员浏览器可访问全平台；管理员签发的个人令牌仍限本人。所有账号的个人任务归属为真实账号ID，不绑某枚凭据。
- `Task.created_by`为可空账号外键；新建任务由服务端赋值，更新不接受创建人字段。历史无法确认归属的记录仅平台范围可见。数据库DDL及历史回填由账号工作包负责。
- `services/tasks.py`、`runs.py`、`task_deletion.py`分别覆盖任务编辑/上传/删除、提交/检查/准备、运行详情/取消/停止；无权访问返回不存在，不返回其他账号业务内容。全局幂等键碰撞仅返回通用冲突，不返回其他人的运行。
- `api/operation_routes.py`在分页和总数查询之前统一过滤任务、版本、运行、通知和任务总览。删除任务后原运行记录继续按原任务账号归属可查。后台control及执行端派发协议保持原有独立授权。
- `services/devices.py`保留共用执行机在线/忙闲信息，个人只可查看同时匹配本人运行ID及任务ID的活动；其他活动置null但仍显示busy。设备列表一次批量查询可见活动，创建账号名称也批量查询，不在列表循环逐项查库。
- 个人范围的通知列表只显示本人任务关联的运行通知，不显示全局机器人测试/离线通知；渠道列表为空。设备配对/撤销与通知配置/测试需要平台权限，通知与设备写服务也有相应检查。

## 用例及结果

`apps/backend/tests/test_account_task_access.py`新增8项多场景集成用例：

| 用例 | 覆盖 |
| --- | --- |
| browser_member_owns_only_created_tasks_and_cannot_forge_creator | 成员创建归属、伪造创建人422、编辑保留归属、Cron配置、分页和统计只计本人 |
| member_cannot_read_or_mutate_other_task_versions_or_runs | 外人任务详情/版本/编辑/上传/删除/运行/检查/准备/运行详情/停止/取消全部拒绝，旧版本及运行未被改动 |
| personal_token_of_admin_is_scoped_and_new_token_keeps_account_tasks | 管理员个人令牌缩权，网页与令牌创建统一归属，同账号新令牌接续旧任务，撤销旧令牌不转移归属 |
| readonly_scopes_and_platform_admin_access | 个人只读只看本人，全平台只读看全部但不能写，平台管理员能编辑他人任务且不改变创建人 |
| cross_account_request_key_conflicts_do_not_return_foreign_result | 他人幂等键冲突不返回运行ID/名称，取消与删除本人任务后历史可查 |
| unattributed_legacy_task_visible_only_to_platform | 历史空归属任务个人不可见、平台可管理 |
| notifications_and_shared_device_activity_do_not_leak_other_accounts | 通知分页/总数隔离、全局通知隐藏、个人渠道为空、他人设备活动脱敏、伪造任务ID不被显示、个人管理设备/机器人被拒绝 |
| member_mcp_and_browser_share_owner_and_cannot_request_platform | 普通账号网页/MCP共享归属，只读范围一致，不能签发平台权限令牌 |

本工作包实际执行：

```text
uv run --project apps/backend --frozen pytest apps/backend/tests/test_account_task_access.py apps/backend/tests/test_platform.py -q --tb=short --junitxml=docs/delivery/2026-12-01-account-permissions/resource-tests.xml
```

结果为**56通过、0失败、0跳过，30.68秒，退出0**。其中新增8项，原平台回归48项。使用根agent提供的独占本机PostgreSQL，连接通过`data/tmp/account-permissions/database.json`注入子进程`AUTOJOBS_TEST_DATABASE_URL`；`PYTHONUTF8=1`。每用例随机schema，执行真实迁移/API/SQL/MCP；设备心跳由受控协议输入，不是物理执行电脑，不向真实通知渠道发消息。

Ruff实际检查上述8个资源源码文件及新增测试文件，退出0。MyPy按现有后端配置检查`access.py/tasks.py/runs.py/devices.py/task_deletion.py/notifications.py/operation_routes.py`共7文件，退出0。命令形式为：

```text
uv run --project apps/backend --frozen ruff check <上述资源源码文件和测试文件>
uv run --project apps/backend --frozen mypy --config-file apps/backend/pyproject.toml <上述7个源码文件>
```

完整构建与跨工作包回归由主线整合执行，本报告不提前宣布通过。

## 失败修复与未验证项

早期接口并行建设期间，首次启动因`WritePlatformAdmin`尚未写入不能收集测试；待接口就绪后重试。初轮8项中5通过、3失败，证据保留`resource-tests-initial.xml`：两项DELETE测试遗漏现有JSON Content-Type，按真实协议补请求体；一项因同时开发的令牌输入尚未接受data_scope，接口完成后通过。没有降低业务断言或修改既有JSON请求规则。另一次回归命令误指定不存在的测试文件，未执行测试，之后按真实文件列表纠正。

本范围未发现未关闭P0/P1。权限只隔离中台数据及操作，不隔离同一Windows账号下脚本的文件/浏览器能力；设备仍是共享资源。独立审查、前端、真实HTTP/浏览器、账号管理并发、数据恢复、生产部署及人工最终确认不由此56项冒充通过。

### 整合回归后的查询数修复

主线完整回归发现P2：创建账号名称的额外批量查询将每页查询由原门禁最多5条增至6条。修复只调整任务列表：将创建账号名称通过LEFT JOIN随原Task分页查询带出，保留历史created_by为空的任务；移除额外账号查询，不改变原门禁。补强历史空归属测试，明确平台列表仍返回该任务且created_by_username为null。

复验命令：

```text
uv run --project apps/backend --frozen pytest apps/backend/tests/test_platform_recovery.py::test_task_page_queries_are_bounded apps/backend/tests/test_account_task_access.py -q --tb=short --junitxml=docs/delivery/2026-12-01-account-permissions/resource-query-fix.xml
uv run --project apps/backend --frozen ruff check apps/backend/src/autojobs/api/operation_routes.py apps/backend/tests/test_account_task_access.py
uv run --project apps/backend --frozen mypy --config-file apps/backend/pyproject.toml apps/backend/src/autojobs/api/operation_routes.py
```

全部退出0；9通过、0失败/跳过，6.77秒，含原查询上限用例及8项资源权限用例；Ruff与MyPy1文件通过。P2已修复，最终整版回归仍由主线执行。

### 配合会话撤销安全修复维持查询预算

独立安全审查后，账号鉴权工作包在取得用户锁后增加一次新的会话有效性查询，修复旧Cookie等待密码重置/角色变更锁后的快照问题。资源工作包仅将设备名称也通过Task LEFT JOIN Device随原分页查询带出，移除原独立设备名称查询；缺失设备时仍保留任务并返回空设备名，没有修改鉴权或放宽原查询门禁。

在新的两查询鉴权已经落地后执行同组9项测试，将XML输出到`resource-auth-query-fix.xml`：9通过、0失败/跳过，6.31秒，退出0；Ruff与MyPy1文件均退出0。原`test_task_page_queries_are_bounded`的`<=5`断言保持不变，最终跨工作包回归由主线继续。

### 设备规模门禁区分鉴权与业务查询

随后完整回归暴露旧`test_device_scale.py`将鉴权固定为一条查询，与已验证必要的锁后会话重验不符。此次仅修订该测试和本说明，没有修改产品鉴权或业务代码，没有笼统放宽总查询上限，也未改任务分页`<=5`门禁。

新检查按SQL结构精确分类：第一条必须为User JOIN LoginSession且`FOR SHARE OF users`、账号启用和会话未撤销条件；第二条必须独立重读LoginSession并带账号ID、未撤销和有效期条件；这两条鉴权各返回1行。其他SQL必须是设备表查询。总览业务必须恰好1条聚合并返回1行；列表业务必须恰好count和分页2条，count返回1行，设备行数必须等于本页实际条数，分页保留LIMIT/OFFSET。10与1000设备规模、20/100页大小、重复页与越界空页、排序/去重/记录总数及字段脱敏断言均保留。

实际命令（仍使用独占测试库与随机schema）：

```text
uv run --project apps/backend --frozen pytest apps/backend/tests/test_device_scale.py -q -s --tb=short --junitxml=docs/delivery/2026-12-01-account-permissions/device-scale-tests.xml
uv run --project apps/backend --frozen ruff check apps/backend/tests/test_device_scale.py
```

均退出0，1通过、0失败/跳过，1.53秒。实测两种规模总览均为2鉴权+1业务=3条，分页均为2鉴权+2业务=4条；每页查询数不随规模增加。10设备总览13.853ms，1000设备总览9.442ms；1000设备20行分页42次最大11.625ms，100行分页10次最大12.199ms。时长仅记录本机当次观测，不宣称生产容量或稳定延迟。原完整回归失败XML由主线保留并安排最终重跑。

## 质量状态

资源工作包开发完成、计划及新增用例已生成、自动化已执行；本范围AI自检通过，待主线全量整合和独立复核。人工验证、CI、人工代码评审、生产发布未执行。Codex自检通过不等于开发自测确认、人工代码评审、CI验证或发布审批通过。
