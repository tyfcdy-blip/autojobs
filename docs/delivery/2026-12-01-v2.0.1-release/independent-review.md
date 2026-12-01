# 2.0.1 升级包与Git边界独立复核

日期2026-12-01；模式独立审查，等级L3。基准`codex/v2.0` / `b75e99f44a8f02a2766ffa507a741e2ca8bb1aa2`。审查者未实现本轮升级状态机或演练脚本；只读代码和公开证据，唯一写入为本记录及独立测试证据。未读取data/tmp私有配置、未操作生产、未执行Git写操作。

## 当前结论

源码与独立单测未发现未关闭P0/P1；三组真实连续升级/恢复演练证据及最终暂存清单已核证通过。本地r1包技术门禁有条件通过，允许主线在用户既有授权内提交和推送；非功能P3空白问题已披露，生产操作仍以现场check及实际回执为准，不能把本地容器结果当生产已升级。

## 代码核对

- 源schema明确仅接受0002或0004，身份仍逐项检查专用数据库、用户、schema与安装注释；0003中间状态仅原迁移的resume链允许。
- 0004补丁路径不调用DDL、不写migration_started、不要求migration_initial。候选只读验证后对所有表/列/序列/部署设置执行完整same_snapshot核对，成员、任务归属和有效令牌不被当成可忽略的新数据。
- 0002原迁移路径继续使用固定镜像、迁移进程内单Settings及同连接/事务身份校验、旧列投影与新增初态核验。迁移一旦开始仍禁止旧版接管。
- 已完成2.0的proxy摘要经check前status验证，proxy_state只从已验证上一journal承接候选SHA，不修改原安装state，不跳过文件归属/字节校验。recovered重试另检查原protected文件与旧首页SHA，再使用上一before摘要。
- 补丁恢复沿用原完整数据摘要门禁；开放新版后已有写入则拒绝回旧程序，保留数据并允许同包resume。resume目标schema使用新record.target_revision，旧记录缺字段时保留0002默认，配置/镜像/容器归属/runtime检查仍保留。
- 未重写旧版恢复框架；正常切换和重复apply仍核对不可变镜像、原Compose环境与资源、历史记录及旧安装入口保护。

## 实际独立测试

Windows工作区，锁定的backend Python环境；数据库、Docker与网络在这些单测中以受控边界替换，不冒充真实连接。

```powershell
$env:PYTHONUTF8='1'
uv run --project apps/backend --frozen pytest tests/integration/test_upgrade_server.py tests/integration/test_upgrade_nginx.py tests/integration/test_upgrade_probe.py tests/integration/test_upgrade_migration.py tests/integration/test_server_bundle.py tests/integration/test_install_nginx.py -q --junitxml=docs/delivery/2026-12-01-v2.0.1-release/review-upgrade.xml
uv run --project apps/backend --frozen ruff check config/deploy/upgrade_server.py tests/integration/test_upgrade_server.py
```

实际退出0，266通过、0失败、0跳过，4.42秒；Ruff退出0。早期150项子集重复验证不累计。新增测试显式以有效令牌/普通成员状态且migration_initial=false证明补丁不迁移；原表或令牌摘要变化拒绝开放；schema白名单、上一proxy归属/恢复后篡改与resume合法新写入均覆盖。

## 交付包独立核对

`AutoJobs-Upgrade-2.0.1-20261201-r1`：22个负载文件，归档23个普通文件（含manifest）；清单大小/SHA逐一核对，流式解压逐项摘要相同，无链接、重复或遗漏；五份升级脚本与当前源码逐字一致。外层SHA文件为UTF8/LF且与实算一致。

- 归档63,602,284字节。
- SHA256：`90ba17957793083a67894ce1e3902bfa863d2c54a1cc51d07d7daaff149e9b1c`。
- manifest SHA256：`f143f62b50a24a9fbeaab73ec92313a2afeee166203ebfee10010fff67191735`。

## Git提交边界检查

对公开的modified/untracked候选324个文件进行只读强特征检查（不读取忽略的私有data/tmp）。私钥、GitHub/OpenAI令牌、项目实际`ajm_`43字符令牌未发现匹配。数据库带口令URL和完整钉钉URL命中7处，全在测试源，实读确认是synthetic/fixture合成值。没有以其内容作为真实凭据，也未回显完整值。

此检查不声称自动化证明绝对没有秘密；最终暂存名单、大小与新生成证据仍需主线在commit前核验。用户已要求打包并同步GitHub，操作由主线执行。Git基准不代表已提交2.0，本轮共同提交既有2.0和2.0.1成果应如实注明。

最终暂存再次核验：从`git cat-file --batch`直接读取458份暂存blob，而非假设工作区等于暂存区；实际私钥、GitHub/OpenAI/项目`ajm_`完整令牌、Fernet密文强特征无命中，禁止的私有data/tmp、压缩包、密钥及依赖目录路径无命中。125份本轮演练JSON（124份三场景及summary）均能解析。此数量对应本次清单核对时点，后续主线补入自身提交/推送记录须继续保持脱敏。

`git diff --cached --check -- apps config scripts tests project.config.json`实际退出0。完整`git diff --cached --check`退出2，仅发现旧原始`backend-tests-initial.xml`失败堆栈行尾空白和五份已验证Skill素材的末尾空行；均无功能或秘密风险，作为P3保留原始证据/既有素材SHA，不伪报完整检查通过。非本轮业务逻辑失败，不需为格式改写原始历史数据。

另实际使用图片查看工具逐一审看7份PNG：`2026-11-30-v2.0/screenshots/mcp-access-{desktop,mobile}.png`、`2026-12-01-account-permissions/account-management{,-mobile}.png`、同目录`local-accounts.png`、`local-member-tasks.png`、`member-tasks.png`。均未显示完整访问令牌、密码、Webhook或签名密钥；MCP列表仅有已撤销令牌短前缀、loopback测试地址，账号与任务内容为合成验收场景。此项为实际视觉核验，不由文本扫描推测。

## 真实演练证据核证

实读`rehearsal/{normal-r1,failure-r1}/results.json`、`invocation.json`、`patch-results.json`、备份目录材料及故障命令/诊断回执，并复核`verify_v201_upgrade.py`的实际断言。审查者没有重复运行完整容器演练，以下为对主线执行证据的独立核验。

- 两场景summary均exit0、passed=true、cleanup=true，results均无cleanup_failures；42和51份JSON证据共93份。
- 两份invocation均绑定r1 manifest `f143f62b50a24a9fbeaab73ec92313a2afeee166203ebfee10010fff67191735`，harness `9035931da4502df00afb07e6be6cd19ca085940b519969a1539c7bedb464a938`与实读当前脚本SHA一致。
- 夹具先真实初装→1.1→2.0，随后通过2.0真实API创建普通成员、平台令牌、个人令牌和归属任务，再执行补丁。正常场景逐项比较完整表、序列、身份、版本、活动轮次、有效设置与环境摘要相同，明确migration_initial=false但未执行迁移。升级后原个人令牌能读取其任务，平台令牌可更新等待时长及删除禁用合成渠道；未发真实钉钉消息。
- 故障第一轮候选验证失败，诊断记录phase=recovered，原2.0入口可访问；第二轮开放API后注入心跳并触发故障，诊断实际recovery_blocked、心跳故障已消耗，recover仍拒绝，随后resume退出0并完成。没有自动回写数据库或用旧备份覆盖新心跳。
- 两场景实际比较账号/任务API原值、旧渠道字段、配置文件及历史备份摘要、原库ACL和共享服务身份不变；MCP新delay与delete经实际HTTPS验证。备份恢复到独占新库实际执行并对照表/序列，原库未被恢复覆盖。跨库恢复使用no-owner/no-acl的边界沿用原恢复程序，不能扩大成跨主机所有者及授权已恢复。
- 包使用Python3.6.15宿主、PostgreSQL17.11、Nginx1.31.1、Compose2.29.1的真实容器验证；实际生产CentOS7/Compose2.27.1没有本轮执行回执。
- 额外直升场景实读`direct-r1/results.json`和`invocation.json`：exit0、passed/cleanup true、无cleanup_failures。harness `ec4957d61106b473b614ba824578d0c40bdfb5c425be7f99466eca196c60b67a`与实读`verify_v201_direct_upgrade.py`一致，manifest同r1。该程序沿用真实1.1→目标0004迁移验收，原账号/配对/任务/定时/环境/通知和恢复断言保留，仅在原渠道预期中增加默认300，并要求实际MCP26工具，未降低原业务字段比较。正常、故障、直升合计124份场景JSON，另有summary。

## 未验证与质量状态

三组真实容器演练及最终暂存清单已核证。实际CentOS7服务器、生产数据、真实群通知、人工验收、人工代码评审与CI未由本审查执行；审查者未自行commit/push，也未假报GitHub同步成功。当前本地技术门禁有条件通过，现场部署仍以实际check和执行回执为准，不能宣称生产已经升级。

Codex自检通过不等于开发自测确认、人工代码评审、CI验证或发布审批通过。
