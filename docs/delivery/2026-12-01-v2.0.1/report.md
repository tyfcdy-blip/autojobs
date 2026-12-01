# 2.0.1 通知优化交付记录

日期2026-12-01；模式全过程开发；等级L3（通知外部调用、删除与并发）；规则版本1.0.0。

## 一、任务闭环

两项功能已开发、测试和构建，生产未部署。Git基准`codex/v2.0` / `b75e99f44a8f02a2766ffa507a741e2ca8bb1aa2`。既有2.0未提交改动全部保留，本轮未commit/push/merge/tag；未访问生产数据库或发送真实群消息。

|需求/工作包|实现|用例与结果|状态|
|---|---|---|---|
|N201-01 可设掉线多久后提醒|ChannelInput、notifications.channel_view/save_channel、ChannelEditor、platformContracts|旧密文默认300、更新省略保留、严格60..86400整数秒、网页精确秒兼容|完成|
|N201-02 恢复后不发陈旧提醒|notifications.check_offline_notice/send_one、control掉线来源标记|短断线、到期、重连再掉线、重试恢复、撤销、已结束运行静默、在线执行端自身异常仍通知|完成|
|N201-03 删除机器人|DELETE渠道路由/notifications.delete_channel、MCP作用域与删除工具|历史保留/FK清空、pending/sending静默、审计、权限/CSRF/重复删除、真实PG发送删除与入队并发|完成|
|N201-04 网页操作|NotificationsPage、ChannelEditor、api、契约与测试|确认/取消/失败留窗/成功/防重复/无权限、默认及边界、61秒编辑保留|完成|
|N201-05 兼容/版本/复核|后端/MCP/前端2.0.1元数据及锁文件、MCP26工具、文档|后端全量与增量、MCP及前端回归、静态与镜像源码核对、跨作者复核|本地完成|

没有数据库结构变更，不新增依赖；通知策略复用原加密配置。设备在线状态、任务失联安全判断仍沿用原阈值，仅钉钉投递等待。原任务、账号、设备身份、定时和环境绑定未重建。删除是显式管理员操作，删除后恢复凭据需要重新添加渠道，不自动恢复整库。

具体范围及前置见[plan.md](plan.md)，后端锁与实现说明见[backend-implementation.md](backend-implementation.md)，操作见[使用说明](../../runbooks/v2.0.1-notifications.md)。

## 二、测试证据

Windows11/Python3.12，独占Docker PostgreSQL17.12，后端各测试随机schema。钉钉边界采用httpx.MockTransport，不模拟数据库、业务状态或锁。全量回归开启真实HTTPS/MCP代理和既有Edge浏览器用例。新页面交互由组件测试验证，新增功能的真人操作及浏览器端到端未单独执行。独占测试容器按ID与所有权标签核验后已清理，见[cleanup.json](cleanup.json)；本机试用库与生产库未使用。

|最终验证集|通过|失败|跳过|退出码/证据|
|---|---:|---:|---:|---|
|后端全量回归|265|0|0|0，[backend-tests.xml](backend-tests.xml)，132.64秒|
|最终通知专项（含最后新增终态失效用例）|19|0|0|0，[backend-notification-targeted.xml](backend-notification-targeted.xml)，10.06秒|
|MCP完整回归|105|0|0|0，[mcp-tests.xml](mcp-tests.xml)|
|前端组件完整回归|175|0|0|0，15文件，[frontend-tests.log](frontend-tests.log)|
|旧升级探针/迁移门禁兼容|49|0|0|0，[compatibility-tests.xml](compatibility-tests.xml)|

后端全量收集用例后增加了1项最终运行状态已变化时静默的用例，并修改对应小分支；最终19项专项按冻结源码复验，覆盖18项重复用例及该新增用例。后端不重复累计为266项；以上总计不重复为**595通过、0失败、0跳过**。并不把专项19项额外全部加到总数。独立审查的重复测试也不另计。

实际命令在仓库根目录执行；连接串从忽略目录注入，不打印原文。该测试库现已移除，私有文件连接不再有效。

```powershell
$env:PYTHONUTF8='1'
$env:AUTOJOBS_TEST_DATABASE_URL=(Get-Content data/tmp/v201/database.json -Raw | ConvertFrom-Json).url
$env:AUTOJOBS_TEST_DOCKER_MCP='1'
$env:AUTOJOBS_ACCOUNT_UI_EVIDENCE=(Join-Path (Get-Location) 'data/tmp/v201/account-ui')
$env:AUTOJOBS_MCP_UI_EVIDENCE=(Join-Path (Get-Location) 'data/tmp/v201/mcp-ui')
uv run --project apps/backend --frozen pytest apps/backend/tests -q --tb=short --junitxml=docs/delivery/2026-12-01-v2.0.1/backend-tests.xml
uv run --project apps/backend --frozen pytest apps/backend/tests/test_notifications_v201.py -q --junitxml=docs/delivery/2026-12-01-v2.0.1/backend-notification-targeted.xml
uv run --project apps/mcp --frozen pytest apps/mcp/tests -q --junitxml=docs/delivery/2026-12-01-v2.0.1/mcp-tests.xml
uv run --project apps/backend --frozen pytest tests/integration/test_upgrade_probe.py tests/integration/test_upgrade_migration.py -q --junitxml=docs/delivery/2026-12-01-v2.0.1/compatibility-tests.xml
pnpm --dir apps/frontend typecheck
pnpm --dir apps/frontend test
$env:VITE_BASE_PATH='/autojobs/'
pnpm --dir apps/frontend build
uv run --project apps/backend --frozen ruff check apps/backend/src apps/backend/tests
uv run --project apps/backend --frozen mypy apps/backend/src
uv run --project apps/mcp --frozen ruff check apps/mcp
uv run --project apps/mcp --frozen mypy apps/mcp/src
python scripts/check_project.py
git -c core.safecrlf=false diff --check
docker build --platform linux/amd64 -f config/deploy/Dockerfile.backend -t autojobs-server:2.0.1-20261201 .
```

最终静态检查/类型检查/前端构建/镜像构建均退出0（backend42、MCP9源码文件）。依赖锁离线更新仅本项目版本2.0.0→2.0.1。镜像中server与MCP均2.0.1，51份Python源码SHA256逐字匹配当前工作区，见[container-build.json](container-build.json)。前端资源`index-DqSne6CG.js`，部署前缀`/autojobs/`。未交付可直接用于生产的2.0→2.0.1升级压缩包，禁止复用仅支持旧schema源的2.0升级器冒充本版升级已验证。

## 三、问题与风险

- P1：首轮把所有reconciling都按掉线检查，可能静默在线执行端进程异常。改为仅control掉线事件显式标记，在线异常照旧立即通知，测试及独立复核通过。
- 直接相关边界：运行已上报终态但未心跳时，旧待核实提醒应失效；补检查Run当前状态并增加测试通过。
- 首轮全量245通过/2失败：旧测试整密文字典未包含新policy、旧测试期待60秒即发送。按新需求补300前无HTTP/零尝试、300后sent，以及旧凭据及新增policy精确断言，最终265通过；未删断言或跳失败用例。新DELETE测试初次漏JSON头导致415，修正请求前置后CSRF仍断言403，保留独立审查初始失败证据。
- 未发现未关闭P0/P1。检查设备到外部HTTP期间恰好重连的消息无法撤回；存量reconciling事件没有来源标记继续原投递，旧device_offline则可重校验。保存/删除需等在途通知，超过原PG5秒锁等待时返回既有脱敏503，查询后重试。
- 无schema变更但旧版不支持新增策略，不能声称简单回旧镜像后仍遵守5分钟策略。删除后记录与凭据不能靠程序无损撤销；重新添加需要管理员凭据。生产发布/恢复路径尚待匹配现场版本的打包与演练。

## 四、质量状态

|门禁|状态|
|---|---|
|Codex开发完成|是，两项功能和MCP闭环完成|
|测试计划/用例已生成|是|
|自动化测试已执行|是，上述证据|
|人工验证已执行|未执行|
|剩余未验证项|真实钉钉、生产、现场网络恢复、独立2.0→2.0.1发布/回退、新交互浏览器人工验收|
|独立复核通过|本地专项有条件通过，见[independent-review.md](independent-review.md)|
|CI通过|本轮未运行CI|
|开发最终确认|待用户最终确认|
|人工代码评审通过|未执行|
|允许发布|当前交付开发成果，不判定生产发布就绪；需匹配当前生产版本准备升级包并演练|

AI自检：**有条件通过**，本地功能验证完成，现场/生产与人工门禁未完成。下一门禁为用户验收以及正式升级包的兼容发布验证。

**Codex自检通过不等于开发自测确认、人工代码评审、CI验证或发布审批通过。**
