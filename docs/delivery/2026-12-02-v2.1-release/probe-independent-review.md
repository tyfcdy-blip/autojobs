# 2.1 升级探针独立复核

日期2026-12-02，模式独立审查，等级L3。本审查者实现本轮升级编排，不在本报告自审`upgrade_server.py`或`upgrade_support.py`；本报告仅核对另一实现者负责的`upgrade_probe.py`和对应探针/迁移保护用例。未改被审查代码，未连接生产或本机试用数据库。

## 结论

探针源码、专项测试及真实旧/新镜像Settings兼容检查通过，未发现本范围未关闭P0/P1。**本地技术门禁有条件通过**；主线最终r2三组真实演练现已完成，本审查者另行实读核证如下，不把证据核对称为自行重跑。r2最终包的探针与实读源码字节相同。

## 逐项核对

- source0004默认只读快照不导入新API令牌模型，不查询新增列；仅在实际revision0005时调用新增初态和投影。旧镜像中的`Database/Settings/TERMINAL`由旧应用本身提供，不依赖新应用包。`--validate`只用于目标镜像迁移后的ORM校验。
- target0005只移除新增`api_tokens`表和`runs.api_token_id/external_request_id`、`audit_events.details`三列，版本行映射为0004。源4原有`users`、成员角色、`tasks.created_by`、`mcp_tokens`及其有效/撤销凭据、未知扩展表全部留在投影；未知旧列按catalog顺序保留，不以ORM字段白名单裁剪。原完整快照仍保留。
- 表行流式逐条读取，按原主键排序；无主键按行JSON的C排序，帧长度区分行拼接边界。旧列类型/nullable/主键参与schema摘要；序列独立核对配置和当前位置。UTC、只读、REPEATABLE READ事务保证本次表内容快照一致；序列不具MVCC，调用方必须冻结写入，此边界未被掩盖。
- 新增初态仅要求API令牌表为空、Run新增两列为NULL、Audit.details为NULL，不要求原MCP令牌为空、原用户全管理员或原任务无归属。新增API使用数据不会被投影静默忽略，而是使migration_initial为false。
- settings_digest只排除精确列举的两个2.1新增字段`api_rate_limit_per_minute`与`api_max_pending_runs`，避免旧Settings13字段与新15字段默认值差异造成假失败；其他Settings及未知扩展内容仍参与摘要。所有`AUTOJOBS_`环境变量（包括新API显式环境设置）完整参与environment_digest，新策略另保留api_settings_sha256。它不作为忽略任意配置漂移的通道。
- guarded_migrate固定迁移head为0005，只允许数据库源4/目标5。在创建连接前比对有效设置及环境摘要，同一个Settings、同一个engine.begin连接内核验database/user/comment/schema和revision，再把该连接传给Alembic。失败事务回滚、连接finally释放；错库或未知版本不会先DDL再发现。
- CLI边界所有未知异常仅返回固定PROBE_FAILED错误码，不输出连接串、密钥、业务内容或traceback。SQL动态标识符统一引用，查询值参数化；只读检查保持只读，不发送钉钉消息。

## 实际验证

在仓库根目录执行：

```powershell
$env:PYTHONUTF8='1'
uv run --project apps/backend --frozen pytest tests/integration/test_upgrade_probe.py tests/integration/test_upgrade_migration.py -q --tb=short --junitxml=docs/delivery/2026-12-02-v2.1-release/probe-review-tests.xml
uv run --project apps/backend --frozen ruff check config/deploy/upgrade_probe.py tests/integration/test_upgrade_probe.py tests/integration/test_upgrade_migration.py
```

实际**58通过、0失败、0跳过，2.12秒，退出0**；Ruff退出0。数据库和迁移连接边界在该组用例被受控替换；其结果不是完整真实PG迁移通过。覆盖未知旧列、原MCP及权限保留、版本/缺表/新增初态拒绝、仅两个默认设置归一、完整环境变化、身份错误前拒绝DDL、同连接事务与异常释放/脱敏。

额外实际运行两个本地镜像：`autojobs-server:2.0.1-20261201`和`autojobs-server:2.1.0-20261202`，均使用`docker run --rm -i --network none --entrypoint python`，从stdin加载同一公开r2探针（命名空间非`__main__`，不执行数据库快照/迁移），在容器内构造合成Settings并调用两种设置摘要函数。源Settings13字段、无API策略；目标15字段、含API策略；归一设置摘要完全一致，旧镜像没有加载`autojobs.persistence.api_tokens`。两次均退出0，未连接网络或数据库。第一次辅助调用遗漏`-i`而未传入stdin，执行失败；补上`-i`后完整重跑通过，未改探针源码。

准确结果见[probe-old-image-check.json](probe-old-image-check.json)。r2包`upgrade_probe.py`与工作区字节一致，SHA256为`1814cf7d66acb776030285465a023c97f49c663c8fc38f844830a82ec0da07b8`。

## 剩余边界

上述镜像检查只验证公开脚本可加载和真实Settings兼容；源4完整snapshot和真实迁移由下面的主线演练证据补足。源版本仅4/5，不能拿本包直接跳过旧1.1升级。生产CentOS7与实际数据库、人工验收、人工代码评审和CI均未由本审查执行。

## 最终r2真实演练证据核证

实读`rehearsal/{normal-r2,failure-r2,target-change-r2}`的results、invocation、v21-results及专项故障回执，并核对`verify_v21_upgrade.py`的实际断言。三组分别退出0、passed/cleanup为true，无cleanup_failures。公开51/58/55份JSON与各自忽略目录的实际产物逐字相同；总164份场景回执。

三组invocation和summary均绑定当前harness SHA256 `8290bc725eabfd91cfdbd2b7a1dcf0f15d22dec9a704185305b0236616ed51e0`及r2 manifest `6026f45602bfe067a8828c9e2a91d607ef4052308f4a6283edd8f83005c98e33`，均由本审查者另行实算核对。不是用r1结果替代最终包。

- 夹具先真实到2.0.1，再以普通成员与平台管理员创建原MCP令牌、保留成员任务归属，并新增禁用的加签机器人（等待420秒），然后迁移4→5。实际断言target为0005、migration_initial=true；legacy_snapshot逐项比较identity/revision/tables/sequences/active_runs/settings/environment全部与frozen相同。随后accounts/tasks/channels/mcp_tokens原API值精确相同，旧个人MCP令牌可读原任务、旧设备令牌仍为原device_id。
- 未把旧阶段`migration-preservation.json`的0002→0004记录误作本轮证据；本轮验证来自新harness的0004→0005断言与`v21-results.json`。原通知密文完整旧表摘要及目标只读解密同时受验，未知原列仍由通用全表投影覆盖；成员、MCP令牌和原归属不要求空或重建。
- failure回执证明真正已提交0005后命中故障，migration_blocked、服务冻结，recover拒绝旧程序，resume至complete且原冻结证据/备份保留。
- target-change回执证明真实迁移子进程的设置门禁拒绝，故障命中、环境字节恢复、源仍0004、错误目标public表/序列数0，冻结后同包resume完成并保留原备份。
- 三组实际pg_dump恢复到独占新库对照表和序列，未覆盖原业务库。恢复使用no-owner/no-acl，原库ACL与备份TOC另验，但不扩大成跨主机授权/角色恢复通过。共享Nginx/PostgreSQL身份与StartedAt、其他项目路由和数据库哨兵保持。

上述为跨作者独立核证主线执行记录，没有在本审查中再次运行三套容器。结合本审查亲自执行的58项专项和真实镜像设置检查，无已知未关闭P0/P1；仍不能替代正式服务器现场check、人工验收或CI。

Codex自检通过不等于开发自测确认、人工代码评审、CI验证或发布审批通过。
