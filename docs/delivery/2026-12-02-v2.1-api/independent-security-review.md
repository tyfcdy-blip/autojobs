# 2.1 外部API安全与兼容独立复核

日期2026-12-02；模式独立审查，等级L3。审查者负责过本轮前端，因此本记录仅独立审查其未实现的后端令牌、API执行、鉴权边界和0005迁移；不将自身前端实现称为独立复核。基准为`codex/v2.0`上2.1本地改动，未访问生产、未执行Git写操作。

## 结论

后端本地技术门禁有条件通过；本轮发现的回退兼容P1已修复并复验，无已知未关闭P0/P1。主线最终全量后端、实际HTTPS/脚本链路、Edge新页面和构建证据已独立核证。人工代码评审、CI和生产发布均未由本记录证明。

## 已核对的边界

- API令牌独立`ajapi_`格式和摘要存储，管理仅Cookie/Origin/CSRF；API与MCP不能自签凭据，外部API不接受网页Cookie/MCP/设备令牌代替Bearer。
- 白名单最多500项，查询全部选定任务是否有效及归属；管理员编辑成员令牌仍按签发人当前角色限制，不能给普通成员平台权限。空白名单不授权新执行；编辑省略有效期保持原到期时间，原密钥不变，撤销后不可重新激活。
- 外部认证按User→ApiToken锁序，核验启用状态、范围、过期、撤销与权限；同令牌事务串行裁决限流和执行，编辑/撤销等待先前已鉴权事务提交，避免管理返回后新请求沿用旧授权。账号停用/角色/密码重置同步撤销API令牌。
- 外部编号按令牌隔离，通过UUIDv5内部编号并结合`(api_token_id,external_request_id)`唯一约束和参数/任务比较，重复相同请求返回原运行，不同任务或参数冲突409。手动运行编号碰撞不能作为API结果返回。
- 新执行复用原Task/Device/Run裁决、参数、队列和安全状态；来源由服务端Actor决定。查询仅该令牌调用的运行，移除任务后仍可读历史，过期/撤销始终先鉴权。结果专用视图不返回日志、参数或配置，复用结果脱敏；reconciling保持未完成，不伪报成功。
- 外部路径限定Bearer入口，JSON读取保持64KiB上限，有非法显式Origin拒绝；浏览器与Agent/MCP原边界不扩大。业务拒绝在创建运行前校验，已鉴权拒绝也记录限流计数。每令牌未完成队列有界。
- 0005只增加表与Run可空字段/关联/唯一约束，存量运行及其它表内容、序列对照；不会回填历史来源。迁移回退在新授权或新来源记录存在时拒绝删除数据。
- 授权变更审计新增可空`AuditEvent.details`，原审计函数新增可选keyword且默认None，原调用语义保持。API令牌save/revoke使用同一业务事务保存before/after策略及added/removed任务编号；明确白名单构造可审计字段，不包含原始令牌、token_hash、prefix或限流状态。更新前快照在锁定令牌后取得，不能把并发更改错误归属到本次操作。

## 缺陷与复验

|编号|等级|发现及修复|结果|
|---|---|---|---|
|API-REVIEW-01|P1|0005最初只拒API记录回退，已有新`source=mcp`但无API令牌时仍可降到0004；旧2.0.1网页仅认manual/schedule，会使运行列表解析失败。实现者将回退保护补为api/mcp新来源均拒绝，不自动改历史，新增真实PG用例。|已关闭，最终专项通过|
|API-REVIEW-02|测试前置|独立初跑31项中30通过，旧任务DELETE实际204而新测试期望200，非业务缺陷；实现者按原协议修正断言，未修改删除接口。|已复验通过，初失败证据保留|
|API-REVIEW-03|覆盖补充|旧表投影迁移用例最初没有存量Run行，不能证明原运行字段值保持；已补真实manual运行且断言before runs恰好1行，再逐旧列比较。|已复验通过|

## 实际执行证据

Windows11工作区，项目锁定Python环境，主线独占PostgreSQL测试库，各用例独立随机schema。未读出或输出私有连接串；不使用生产或本地试用库。外部HTTP/执行端在专项测试中隔离，不把这些测试冒充真实Windows执行端全链路。

```powershell
$env:PYTHONUTF8='1'
$env:AUTOJOBS_TEST_DATABASE_URL=(Get-Content data/tmp/v21-api/database.json -Raw | ConvertFrom-Json).url
uv run --project apps/backend --frozen pytest apps/backend/tests/test_api_tokens.py apps/backend/tests/test_api_migration.py apps/backend/tests/test_open_api.py -q --tb=short --junitxml=docs/delivery/2026-12-02-v2.1-api/independent-api-final.xml
```

最终冻结并纳入授权审计后的独立复验退出0：**35通过、0失败、0跳过，20.23秒**，见[独立测试](independent-api-final.xml)。包含真实PG令牌编辑与在途鉴权互斥、请求并发去重、账号变化撤销、MCP目的隔离、来源、限流、白名单/历史查询、迁移旧列保持与回退拒绝，以及授权审计前后权限/移除任务差异且无令牌/摘要泄露。迁移测试对新增audit details仅剔除此已知新列后比较原五列；原审计记录非空，并在允许的空新数据情况下降回再核对全部原记录。首次尝试尚未创建的迁移测试文件退出4，没有运行用例，未当成通过；初31项30通过/1测试断言失败的结果留在`independent-api-tests.xml`。审计增加前34项独立复验通过是中间结果，不与最终35项重复累计。

## 主线最终证据核证

审查者实际读取下列文件，并核对测试节点和当前源码/静态产物摘要；没有把主线执行描述为审查者独立重跑。

|证据|核证结果|
|---|---|
|`backend-final.xml`|303测试，0失败/0错误/0跳过；`tests.test_open_api_http.test_https_external_trigger_script_result_and_edit_scope`与`test_api_token_browser_create_edit_revoke`均存在且无failure/error/skipped子节点，分别1.383秒、2.611秒|
|`mcp-tests.xml`|105测试，0失败/0错误/0跳过|
|`http-chain.xml`|5测试，0失败/0错误/0跳过；为已有全量覆盖的针对性复验，不重复累计|
|`data/tmp/v21-api/frontend-tests.log`|实际Vitest输出186通过、16文件通过，2.10秒；未把本审查实施的前端测试称为独立代码审查|
|`container-build.json`|2.1.0镜像记录48份后端Python源码摘要；逐一实算当前工作区SHA256全部匹配，source_matches=true、exit_code=0|
|`frontend-build.json`|2.1.0、typecheck/build退出0、186通过/16文件；3份静态资源摘要与当前dist逐一相同（JS `index-DMOpHhkb.js`）|

已只读核对HTTPS集成代码：使用真实TLS/数据库、现有任务协议及实际脚本子进程，外部接口触发后轮询结果，并编辑/撤销授权；Agent监督边界通过既有协议接收端隔离，不能解释为真实Windows监督进程或现场电脑完整链路已测试。Edge页面创建/编辑/撤销通过真实后端，测试运行时登录材料位于临时目录且finally删除；不公开令牌。

新`docs/runbooks/external-api.md`与实际认证、参数整组覆盖、相对API根URL、202语义、幂等、查询范围、限流/队列设置及发布边界相符；示例输出目录类型与实际协议一致，未承诺文件上传或回调。文档如实说明参数仍须脚本自行限制业务目录，没有将任务白名单误称为文件系统沙箱。

剩余门禁：限流/队列现场容量、生产升级包兼容/恢复、真实网络与用户验收。当前不允许把旧0004硬编码升级器用于0005；生产部署需另行适配与演练。完整功能测试通过与本地源码构建匹配不等于生产已上线、CI通过或人工批准。

**Codex自检通过不等于开发自测确认、人工代码评审、CI验证或发布审批通过。**
