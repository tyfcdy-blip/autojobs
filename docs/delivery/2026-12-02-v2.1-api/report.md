# 2.1 外部API与可编辑任务授权交付

日期2026-12-02，模式全过程开发，等级L3（认证/授权/数据库增量迁移/并发），规则版本1.0.0。

## 一、任务闭环

**外部HTTP API、可编辑API令牌和四来源运行记录已开发并完成本地验证。生产及原本机试用实例尚未切换。** 本轮未commit/push、未部署、未迁移生产或原本机试用库，未发送真实钉钉消息。基准`codex/v2.0`、`9c966255237c0f0d4be4ccdab7d91fbc2e89ee31`，开工工作区干净。

|需求/工作包|实现|用例/结果|状态|
|---|---|---|---|
|API21-01 独立API令牌|api_token_routes、services/api_tokens、persistence/api_tokens、accounts撤销分支|创建仅显原文一次、编辑不换secret、省略有效期保留、任务500/空白名单、owner上限、CSRF、到期撤销和账号变更、真实并发编辑等待|完成|
|API21-01 可追溯授权编辑|AuditEvent.details、auth.audit可选keyword、0005迁移、token before/after差异|准确记录actor及任务增删/权限/期限前后，无原文/hash；同事务提交|完成|
|API21-02 外部触发与查询|open_routes、services/open_api、middleware专用边界、原runs.submit/enqueue扩展|Bearer用途隔离、参数协议、202异步、终态结果、token间隔离、移除任务历史可查、幂等/冲突/并发/速率/队列上限|完成|
|API21-02 来源与调用元数据|Actor.source、routes MCP标记、Run关联/请求号/快照、列表source过滤和通知文案|manual/schedule/mcp/api服务端判定、跨入口UUID冲突拒绝、不重写历史来源|完成|
|API21-03 网页管理与查询|ApiAccessPage、ApiTokenEditor、apiTokenContracts/api、App、RunDetail/RunsPage/runPresentation|多页任务完整性、500白名单、10000任务/1000页上限、编辑/撤销/失败/防重/secret清理、来源筛选、旧响应新增可空字段兼容|完成|
|API21-04 数据与全链路兼容|0005_external_api、旧迁移测试、新test_open_api_http、完整后端/MCP/Vue|旧表原列/非空运行/审计/序列不变、空数据回退重升、安全拒降、真实TLS脚本+Edge链路|完成本地验证|
|API21-05 独立复核|independent-security-review及token-independent-review|跨作者只读代码/用例/证据复核，发现问题修复并复验|完成，AI复核|

对应计划与前置见[plan.md](plan.md)，面向接入方的完整说明见[external-api.md](../../runbooks/external-api.md)，公共协议见[API_CONTRACT](../../../apps/backend/API_CONTRACT.md)。没有增加回调、同步长等待、产物下载、任意命令或远程脚本上传入口，外部运行沿用原队列/环境/参数/安全裁决，执行端协议不变。

修改范围为上述后端/前端/迁移与测试、主入口/设置、版本元数据及文档。后端和网页版本2.1.0；MCP包仍2.0.1、26工具（未新增MCP工具），后端准确识别MCP触发来源；协议包未改。锁文件仅更新本项目后端版本，没有新增重要外部依赖或升级核心栈。

## 二、测试证据

环境Windows11/Python3.12/uv/pytest，独占Docker PostgreSQL17.12，Vue/Vitest/TypeScript、真实Edge、TLS和Nginx代理回归。每个数据库用例独立随机schema；合成账号、任务及令牌，机器人不真实投递。原本机数据库与生产不参与。

|最终验证集（不重复累计专项）|通过|失败|跳过|退出码/证据|
|---|---:|---:|---:|---|
|后端完整回归|303|0|0|0，[backend-final.xml](backend-final.xml)，165.20秒|
|MCP完整回归|105|0|0|0，[mcp-tests.xml](mcp-tests.xml)|
|Vue组件完整回归|186|0|0|0，16文件，[frontend-build.json](frontend-build.json)及本轮工具输出|
|合计|**594**|**0**|**0**|不加重复的下列专项|

新增API令牌/迁移专项23项、外部运行专项12项、前端新增11项均包含于上述完整验证。独立token专项23项与安全专项35项、独立前端11项是重复复验，不另加总数。主线针对性[http-chain.xml](http-chain.xml)5项包含新HTTPS与Edge两项，以及受影响旧迁移3项，也不重复计数。

真实HTTPS用例实际完成：上传任务包、环境检查协议回执、API触发、幂等重试、下载任务包、Python模板脚本子进程写本地文件、回传ScriptOutcome、外部HTTP获取成功结果、修改令牌移除任务后仍查原结果、拒绝新触发及撤销后401。执行端监督进程通过既有协议接收端隔离，脚本子进程/数据库/API/TLS不Mock，不能声称已测试两台实际Windows电脑的监督、锁屏、重启或真实外部业务系统。

新增真实Edge用例通过后端创建任务，登录API接入页面、生成令牌、编辑白名单为空、秘密清除及不进浏览器存储、撤销、390px无页面溢出。仅浏览器夹具对临时自签TLS采用例外；HTTP API链路使用专用CA正常验证。运行时测试密码/令牌不进入截图、trace或公开日志，临时登录文件finally移除。

限流使用数据库每令牌固定窗口计数，默认120请求/分钟；默认20个未结束轮次。真实PG并发测试验证同token重复提交只创建一轮、编辑/撤销等待在途授权事务。没有独立压力或吞吐基准，不据功能并发测试宣称生产容量。参数沿用现有TaskParameter整组覆盖及Windows绝对路径校验，没有增加业务参数schema或文件目录沙箱。

实际主要命令（仓库根目录）：

```powershell
$env:PYTHONUTF8='1'
$env:AUTOJOBS_TEST_DATABASE_URL=(Get-Content data/tmp/v21-api/database.json -Raw | ConvertFrom-Json).url
$env:AUTOJOBS_TEST_DOCKER_MCP='1'
$env:AUTOJOBS_ACCOUNT_UI_EVIDENCE=(Join-Path (Get-Location) 'data/tmp/v21-api/account-ui')
$env:AUTOJOBS_MCP_UI_EVIDENCE=(Join-Path (Get-Location) 'data/tmp/v21-api/mcp-ui')
uv run --project apps/backend --frozen pytest apps/backend/tests -q --tb=short --junitxml=docs/delivery/2026-12-02-v2.1-api/backend-final.xml
uv run --project apps/mcp --frozen pytest apps/mcp/tests -q --junitxml=docs/delivery/2026-12-02-v2.1-api/mcp-tests.xml
pnpm --dir apps/frontend typecheck
pnpm --dir apps/frontend test
$env:VITE_BASE_PATH='/autojobs/'
pnpm --dir apps/frontend build
uv run --project apps/backend --frozen ruff check apps/backend/src apps/backend/tests
uv run --project apps/backend --frozen mypy apps/backend/src
uv build apps/backend --out-dir data/tmp/v21-api/backend-dist
docker build --platform linux/amd64 -f config/deploy/Dockerfile.backend -t autojobs-server:2.1.0-local-api .
python scripts/check_project.py
git -c core.safecrlf=false diff --check
```

最终验证/构建退出0。Mypy48源码无问题，后端wheel及sdist已构建。镜像48份后端Python源码SHA逐一匹配当前工作区，版本2.1.0，见[container-build.json](container-build.json)。前端3份静态资源摘要见[frontend-build.json](frontend-build.json)（JS index-DMOpHhkb.js）。测试专用容器已按ID/标签核验后清理，[cleanup.json](cleanup.json)；私有数据库记录中的连接已失效。

## 三、问题、修复与剩余风险

- P1（已关闭）：0005最初仅按API凭据/来源保护降级，可能允许新增MCP来源回到不能识别该来源的旧版页面。新增api/mcp来源拒降及真实PG复验，不自动重写历史。
- 审计需求差距（已关闭）：原AuditEvent只有操作/目标，不能说明白名单具体增减；增加可空JSONB details与策略快照/增删ID、同事务审计，测试与跨作者复验通过。
- 幂等边界（已修复）：内部UUIDv5可由公开ID算出，原幂等仅比较任务/参数；现在同时校验api_token_id和external_request_id，防止把手工轮次当成API轮次返回。跨入口冲突真实测试通过。
- 初次全量277通过/2失败是旧迁移测试按旧head/列集合快照：增加对新表/列的排除投影（原业务列仍全部精确比较）与事务回滚后正确0005断言，最终全量303通过。初始JUnit保留为backend-initial.xml。新增令牌测试初次误期待已有DELETE200，纠正为原204；前端501项上限用例初始分页假数据不自洽，改为真实分页fixture后保留原上限断言。未删测/降低断言/跳失败。
- Root集成测试初次Ruff导入顺序与夹具命名警告已修复并复验。首轮独立token复核在审计增量前22项，最终23项以最新复验为准。首次外部专项证据因目录误命名已保留迁移到open-api-initial.xml，内容不重写。
- 无已知未关闭P0/P1。普通HTTP拒绝不会伪造Run行；本版不提供独立HTTP请求日志后台，已有运行记录追踪已受理API调用，业务拒绝令牌计数仍保留。文件路径不代表文件下载服务，脚本对外部副作用仍需业务幂等。取消/停止由中台原操作控制，本版API不提供停止权限。
- 生产与原试用实例需要显式0005迁移并按维护窗口更新，不在服务启动时自动迁移。新API令牌（含已撤销）或新来源记录存在时拒绝破坏性降级。现有2.0.1升级器固定旧head，不能直接拿来部署2.1；本轮未交付正式生产升级包、完整生产备份恢复或真实灾难恢复演练。

## 四、质量状态

|项目|状态|
|---|---|
|Codex开发完成|是，约定首版范围完成|
|计划/用例已生成|是，需求—实现—用例—证据已追踪|
|自动化测试已执行|是，594通过/0失败/0跳过|
|人工验证已执行|未执行，不把Edge自动化或AI复核称为人工|
|剩余未验证项|真实业务系统/Windows监督与现场电脑、生产升级及备份恢复、容量压测、用户最终验收|
|独立复核通过|本地有条件通过，见[independent-security-review.md](independent-security-review.md)及[token-independent-review.md](token-independent-review.md)，跨作者AI复核|
|CI通过|本轮未运行/核验CI|
|开发最终确认|待用户最终确认|
|人工代码评审通过|未执行人工评审|
|允许发布|当前开发成果不等同生产发布就绪；需正式升级/恢复包与现场验证门禁|

AI自检：**有条件通过**，本地实现和关键证据齐全，无已知未关闭P0/P1；剩余边界已披露。下一门禁为用户验收、后续明确要求时准备匹配的保留配置升级包和生产验证。

**Codex自检通过不等于开发自测确认、人工代码评审、CI验证或发布审批通过。**
