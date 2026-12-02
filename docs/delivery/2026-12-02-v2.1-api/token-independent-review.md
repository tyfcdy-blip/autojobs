# API令牌与迁移独立复核

日期2026-12-02；模式独立审查；等级L3。审查者未实现API令牌服务、管理路由、账号撤销或0005迁移，仅只读核对并执行独立测试，未改被审查代码。审查者是外部运行接口实现者，因此本报告不自审该接口或运行来源逻辑，不替代全模块独立复核。

## 范围与当前结论

范围：`services/api_tokens.py`、`api/api_token_routes.py`、`persistence/api_tokens.py`、`services/accounts.py`新增撤销分支、`migrations/versions/0005_external_api.py`及对应test_api_tokens/test_api_migration。

目前未发现未关闭P0/P1；令牌权限与迁移技术边界有条件通过。首轮发现P2审计明细缺口，主线与令牌实现者已补充可空JSONB详情及策略前后快照，新增真实测试并经本次独立复验关闭；当前支持按actor/action/target/time与details追溯哪些任务被增加或移除、权限及有效期如何变化。

## 权限与生命周期核对

- 独立`ajapi_`用途前缀与随机256bit秘密；只持久化摘要，原文仅签发返回。列表和修改响应使用view无token_hash或完整secret，修改不生成新原文；前缀不足以恢复完整令牌。
- 管理路由沿用Cookie/Origin/CSRF；不把API/MCP Bearer直接接受为网页管理身份，MCP显式许可列表不含API令牌自签入口。
- 创建归属固定为调用账号；修改保持原created_by。普通账号查/改他人返回404；平台管理员代改成员令牌时，授权按成员owner角色和个人任务归属校验，不能按管理员本人的权限突破owner上限。
- 任务白名单批量查询而非逐条远程调用；最多500、无重复、UUID有效、任务存在且非删除；个人范围必须为owner任务，平台范围须owner仍为管理员。空白名单无执行目标。
- scope仅read与execute，read必需；修改省略有效期不延期，显式有效期按当前时刻更新。已撤销令牌不能复活，过期/撤销/停用/平台账号降权均拒绝认证。
- 请求认证遵循owner共享行锁→token独占行锁，取行使用populate_existing重验；修改/撤销先owner同序锁再token独占锁，避免计数/lastused共享锁升级死锁。已授权事务完成后编辑才返回，后续请求用新范围。
- rate窗口和计数数据库持久化，同token独占锁串行确认，多进程不靠内存字典。账号停用/角色/密码改变在原账号独占锁内撤销全部API令牌，事务提交后不能继续使用旧授权。
- 曾怀疑expires_in_days的Field不strict而接受true；实际TokenInput继承BrowserModel的strict=True，实读及bool非法测试确认拒绝，故排除此候选而非记为已修复缺陷。

## 迁移与恢复边界

0005只增加API令牌表及runs两个可空关联字段、唯一约束与索引，不回填历史source、不修改历史业务字段。真实测试比较旧表全行、runs原列投影与序列，安全空态downgrade后再升级可恢复；已有API令牌（包括撤销的）或API关联/source数据时拒绝降级。新MCP source同样阻断旧前端不识别来源的降级，不以删除API凭据掩盖兼容差异。

这些是隔离PostgreSQL迁移验证，不等于生产备份恢复或版本升级发布演练。

## 独立执行证据

```powershell
$env:PYTHONUTF8='1'
$env:AUTOJOBS_TEST_DATABASE_URL=(Get-Content data/tmp/v21-api/database.json -Raw | ConvertFrom-Json).url
uv run --project apps/backend --frozen pytest apps/backend/tests/test_api_tokens.py apps/backend/tests/test_api_migration.py -q --tb=short --junitxml=docs/delivery/2026-12-02-v2.1-api/token-review-tests.xml
```

实际退出0，22通过、0失败、0跳过，11.06秒。证据为[token-review-tests.xml](token-review-tests.xml)。测试使用真实隔离PG与合成账号/任务，不连接生产或真实钉钉。覆盖有效期省略、secret不旋转、不返回原文、非法输入与白名单、跨owner管理员上限、成员隔离、CSRF、撤销/到期、数据库限流、账号撤销、真实并发编辑等待已授权事务、旧数据/序列与降级阻断。

尚未独立执行账号撤销与API请求并发竞争的新增专项，代码锁顺序已核对；既有账号并发测试及主线全量结果另行记录。没有伪造人工代码评审、CI、生产部署或真实群送达。

Codex自检通过不等于开发自测确认、人工代码评审、CI验证或发布审批通过。


## 授权变更审计增量复验

主线新增AuditEvent.details可空JSONB，auth.audit以可选keyword传入，旧调用不需修改；0005增加该列且旧记录为NULL。令牌服务在修改对象前复制name/data_scope/scopes/allowed_task_ids/expires_at/revoked_at，随后构造after、added_task_ids和removed_task_ids，创建/编辑/撤销与业务更新同事务提交。snapshot显式白名单不包含token_hash、prefix或完整token；主线新增test_task_authorization_audit_keeps_diff_without_secret验证actor、任务移除、scope前后及秘密不出现。

审查者实际重读新增模型、auth helper、迁移和服务/测试；未修改实现。2026-12-02再次执行上节相同token/migration完整专项，仅JUnit输出改为`docs/delivery/2026-12-02-v2.1-api/token-review-tests-final.xml`。实际退出0，**23通过、0失败、0跳过，13.02秒**，包含新增审计用例与原迁移保留/降级保护回归。

P2审计明细缺口已关闭，无已知未关闭P0/P1/P2。独立复核本地有条件通过，未执行生产部署、正式升级包/备份恢复、人工代码评审、CI或真实业务系统接入；完整全链路及最终全量结果以主线报告为准。


## 跨作者API接入页面与最终证据核证

审查范围补充为本人未实施的`ApiTokenEditor.vue`、`ApiAccessPage.vue`、apiTokenContracts及api-access组件测试。未自审本人实现的open_api/open_routes或核心运行来源改动。

- 管理页操作沿用网页会话/CSRF封装，任务授权选择以token.created_by（新建为当前账号）为owner过滤；普通账号不能在UI选择platform。管理员代改成员时UI说明账号上限，后端仍按owner验证，不能由页面选择突破权限。
- 可授权任务完整翻页读取，设总数10000/页数1000上限；分页总数变化、无进展、缺页或最终计数不一致均阻止保存而不使用部分授权清单。单token最多500，失效/不可授权旧ID明确提示移除，切scope清除越界选择。
- 编辑表单默认不带expires_in_days；只有显式重设才发送，避免改名无意延期。read权限固定保留，execute独立切换。撤销/编辑失败保留可见错误，待提交时阻止重复请求。
- 创建仅在成功回调内保存完整secret于本弹窗ref，默认密码框遮盖；显示/复制为显式操作，关闭及卸载时清空ref，卸载中止任务读取请求。列表解析/展示不持有原始secret，编辑不要求重新输入secret。
- 生产API根地址从Vite BASE_URL加api/open/v1构建，保留/autojobs部署前缀，无固定生产域名。用户输入/任务名称/令牌标签均按Vue文本插值，未发现v-html或将凭据写入localStorage/日志的代码。

独立实际执行`pnpm --dir apps/frontend test -- api-access.test.ts`，退出0，11通过、0失败、0跳过，1个文件。涵盖旧合约/令牌秘密边界、CSRF更新请求、任务多选/个人范围/失效ID、有效期省略、创建失败和遮盖、加载重试/防重复、列表编辑撤销、来源筛选、分页异常及501上限。该组件测试不等同于真实浏览器，主线另有Edge证据。

另外实读最终`backend-final.xml`与`mcp-tests.xml`：后端303通过、MCP105通过，均0失败/错误/跳过；前述执行者为主线，本审查没有把它们称为独立重跑。实读`container-build.json`的版本2.1.0、image/source_matches/exit0，并逐一计算48份当前后端Python源码SHA256与记录比较一致；未再次构建镜像或连接生产。真实HTTPS/Edge以及脚本子进程链路范围以主线测试实现与最终报告为准。

跨作者UI与最终证据核证未发现新增P0/P1；本地有条件通过。生产部署/正式升级恢复、真实外部系统与群通知、人工验收及CI仍未验证。Codex自检不替代人工代码评审、开发自测确认、CI或发布审批。
