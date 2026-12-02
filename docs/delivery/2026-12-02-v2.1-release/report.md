# 2.1 保留配置升级包交付

日期2026-12-02。模式全过程开发，等级L3（数据库增量迁移、权限兼容及恢复），规则1.0.0。

## 一、任务闭环

用户授权打包更新，沿用GitHub版本同步要求。本轮基准`codex/v2.0` / `9c966255237c0f0d4be4ccdab7d91fbc2e89ee31`，已有完整2.1未提交改动全部保留；发布分支新建为`codex/v2.1`。应用功能见[开发报告](../2026-12-02-v2.1-api/report.md)，本轮适配升级脚本，不改已验证应用逻辑。不连接生产库、不修改生产账号/配置、不向真实群发送测试消息；实际上线仍需操作者上传和执行后的回执。

|工作包|实现/验证|状态|
|---|---|---|
|REL21-01 新迁移探针|upgrade_probe.py、test_upgrade_probe/migration；旧4→新5完整旧列投影及新增API初态、同连接固定head5迁移、防错库、原设置摘要|本地专项完成|
|REL21-02 编排边界|upgrade_server/support、test_upgrade_server；仅4/5来源，未知源拒绝，原journal/proxy/override/备份继承、迁移失败冻结、同包resume|本地专项完成|
|REL21-03 真实升级/恢复|verify_v21_upgrade.py独占三场景；旧账户/成员/MCPtoken/归属/任务/参数/环境/定时/签名机器人保持，真实backup恢复、API/MCP新链与共享服务|三场景均退出0、passed/cleanup true，无清理失败|
|REL21-04 包/Git/复核|正式镜像与前端摘要、22负载白名单/归档、SHA/LF/mtime、跨作者审查、公开秘密扫描及Git官方远端校验|完成，源码提交70c35d5已推送且远端摘要一致|

升级仅从数据库0004（2.0/2.0.1）到0005，或0005同结构更新；0002/0003需先用已验证2.0.1包完成更新，不能删除状态或改写版本号绕过。新增api_tokens表、runs两列及约束、audit_events.details，所有原表原列（含未知扩展字段）、序列和配置必须保持。已有成员/MCP令牌/归属不被要求重置为旧迁移初态。

来源旧镜像13项Settings与新镜像15项的差异仅两项新增API默认策略；摘要只排除这两个已知字段并另记API策略摘要，全部AUTOJOBS环境摘要仍完整，其他设置不放宽。独立真实旧/新镜像禁网加载同探针证明归一摘要相同，旧镜像不导入新API模型，见[probe-old-image-check.json](probe-old-image-check.json)。

## 二、测试证据

主线升级联合回归 **279通过、0失败、0跳过，退出0，5.31秒**，见[upgrade-tests.xml](upgrade-tests.xml)。独立flow221项、probe58项是重复核验，不另累计；Ruff/格式/Python3.6语法/限定差异检查通过。已验证应用源码未变，沿用开发轮594项通过与真实TLS/Edge/脚本子进程证据，不重复运行未变应用全量；正式镜像48份后台Python源码与当前文件逐一相同，前端3份资源摘要相同，见[application-build.json](application-build.json)。

演练在独占Linux容器/卷/网络/随机端口执行，实际宿主入口Python3.6.15、Compose2.29.1、PostgreSQL17.11、Nginx1.31.1；不是生产CentOS7/Compose2.27.1实际执行。合成账号/任务/禁用签名机器人，钉钉不外送；数据库、备份恢复、迁移、HTTPS和MCP调用不Mock，故障仅夹具命令边界注入。

三条最终路线为：正常更新；实际迁移至0005后验证失败、保持冻结并resume；命名迁移进程启动边界改变数据库连接、拒绝错库、恢复原配置后resume。精确命令、退出码、包manifest和harness摘要保存在rehearsal下，不用早期r1证据冒充r2。

最终r2三场景已全部完成，均exit0、passed=true、cleanup=true，无cleanup_failures。证据见[汇总](rehearsal/summary.json)及[演练报告](rehearsal-report.md)，164份场景JSON分别为normal51/failure58/target-change55，另有summary/static-checks。三份invocation均绑定当前harness SHA`8290bc725eabfd91cfdbd2b7a1dcf0f15d22dec9a704185305b0236616ed51e0`及r2manifest；所有夹具资源已按归属清理，原本机数据库保留。

[迁移故障回执](rehearsal/failure-r2/v21-migration-recovery.json)确认真实0005后故障命中、migration_blocked及recover仍拒绝退旧、原备份保留、同包resume完成。[错库回执](rehearsal/target-change-r2/v21-target-change.json)确认真实guard拒绝设置变化、源仍0004、错误目标库表及序列0、环境恢复后resume成功，未在错误库执行DDL。

原链真实建立初装→1.1→2.0→2.0.1，带普通成员、个人/平台MCP令牌、归属任务、历史脚本包、参数/环境/计划后升级。每场景含6份37,751,520字节任务包、应用各192MiB限制，此限定规模不代表任意生产容量。原专用库备份实际恢复到隔离库核对内容/序列，使用no-owner/no-acl；原库ACL未变、TOC保留授权和注释材料，不扩大成跨主机角色/授权已完整恢复。

本升级harness在目标2.1实际调用原MCP令牌get_task/run_task并确认source=mcp；API实际创建令牌、幂等触发、改空白名单后继续查旧轮、取消合成排队轮次后终态200。它验证的是受理/结果状态链（取消轮result为null），不冒称现场脚本业务执行成功；实际Python脚本输出和TLS结果回传已由开发轮真实子进程用例验证。目标MCP工具数26由开发轮实际测试证明，不把父harness在旧2.0阶段的tools/list误记为目标独立计数。

主要实际命令（根目录）：

```powershell
$env:PYTHONUTF8='1'
uv run --project apps/backend --frozen pytest tests/integration/test_upgrade_server.py tests/integration/test_upgrade_probe.py tests/integration/test_upgrade_migration.py tests/integration/test_upgrade_nginx.py tests/integration/test_server_bundle.py tests/integration/test_install_nginx.py -q --junitxml=docs/delivery/2026-12-02-v2.1-release/upgrade-tests.xml
uv run --project apps/backend --frozen ruff check config/deploy/upgrade_probe.py config/deploy/upgrade_server.py config/deploy/upgrade_support.py tests/integration/test_upgrade_server.py tests/integration/test_upgrade_probe.py tests/integration/test_upgrade_migration.py
python scripts/build_server_bundle.py --output data/tmp/v21-release/AutoJobs-Upgrade-2.1.0-20261202-r2 --image autojobs-server:2.1.0-20261202 --frontend-dir apps/frontend/dist
python scripts/check_project.py
git -c core.safecrlf=false diff --check
pwsh -NoProfile -File scripts/github_sync.ps1 -Action check
pwsh -NoProfile -File scripts/github_sync.ps1 -Action fetch
```

上述最终退出0。原已构建且源码验证的`autojobs-server:2.1.0-local-api`正式标记为`autojobs-server:2.1.0-20261202`，没有用换名代替源码验证，随后在正式镜像禁网容器中重新计算48源码SHA并与工作区一致。

暂存检查补充：首次完整`git diff --cached --check`退出2，仅两处开发轮原始backend-initial.xml失败堆栈尾空格（SQL尾空格及异常空行）。为保留原始证据不改写报告原文，作为非功能P3披露；限定源码/配置/脚本/测试的暂存差异检查退出0，不假称完整暂存空白检查无告警。私有配置、数据、密钥、备份和压缩包不进入Git。

真实演练通过backend Python运行`tests/integration/verify_v21_upgrade.py`，包含`--old-bundle-dir data/tmp/AutoJobs-Server-20261123-Container-Test --v11-bundle-dir data/tmp/v11-delivery/AutoJobs-Upgrade-1.1.0-20261128-r5 --v2-bundle-dir data/tmp/v2-delivery/AutoJobs-Upgrade-2.0.0-20261201-r2 --v201-bundle-dir data/tmp/v2-delivery/AutoJobs-Upgrade-2.0.1-20261201-r1 --bundle-dir data/tmp/v21-release/AutoJobs-Upgrade-2.1.0-20261202-r2 --evidence-dir <独占目录>`，故障/错库选项以各invocation.json实际参数为准。

## 三、交付、缺陷与风险

最终包`data/tmp/v21-release/AutoJobs-Upgrade-2.1.0-20261202-r2.tar.gz`，**63,607,979字节**，同目录`.SHA256SUMS.txt`为UTF8/LF。SHA256：

```text
053d1a351edf52eddff3dc63a70b035421cf8d24f76b1d25bd40d7542e70f0c7
```

清单摘要`6026f45602bfe067a8828c9e2a91d607ef4052308f4a6283edd8f83005c98e33`，镜像ID及其他参数见[artifacts.json](artifacts.json)。22份负载/23归档文件逐项size+SHA、源码字节、正常时间戳和校验LF经主线与跨作者确认。打包基准如实记录9c96625及dirty=true，后续Git提交不改变既已验证产物，不假称基准提交包含新代码。仅r2交付；r1生成后探针最后格式化改变字节，已重新封包，初步r1演练不计最终发布证据。

当前没有源码级未关闭P0/P1。原流程测试fixture漏更新字符串断言已修复126项全过；独立镜像辅助首命令缺-i已纠正并实际重跑，未把失败算通过。正式包只有发布探针/编排改动，应用开发轮问题与复验见原开发报告。

恢复规则：迁移开始后禁止自动退旧或整库覆盖；API开放后新令牌/调用/MCP与心跳等合法数据全部保留，同包resume继续。旧程序不能完整理解0005和新来源记录，不能仅换旧镜像当作安全回退。备份恢复仅隔离验证，真实灾难恢复仍需停写、核验并处理新增数据。共享服务容器不重启，原站点/网络/密钥/计划不重置。源或配置不符合时宁可预检停止，不强行覆盖。

实际服务器/证书/磁盘与Compose2.27.1、真实业务系统/执行电脑完整业务、真实群送达、生产备份灾难恢复及容量压测未验证；维护跨时点按原队列期限处理，不承诺零漏跑。人工代码评审/最终验收与CI也未执行。详见[服务器操作](../../runbooks/v2.1-production-upgrade.md)。

## 四、质量状态

|项目|状态|
|---|---|
|Codex开发完成|是，2.1兼容迁移与最终包完成|
|计划/用例生成|是，REL21追踪与新旧用例|
|自动化执行|是，279联合测试和最终r2三组真实演练全部通过|
|人工验证执行|未执行，不把自动化/AI审查称作人工|
|剩余未验证|真实生产执行/现场check、人工验收、真实业务与灾难恢复、CI|
|独立复核|两份本地技术门禁有条件通过，见[flow](flow-independent-review.md)与[probe](probe-independent-review.md)，跨作者不自审|
|CI通过|本轮未核验CI|
|开发最终确认|待用户验收|
|人工代码评审通过|未执行人工评审|
|允许发布|用户授权打包更新；本地技术门禁与现场check约束，未宣称服务器已更新|

### Git交付回执

2026-12-02，247份公开文件提交为`70c35d53f2277b13e53beff6dea57098fa85e2e6`（`feat: deliver AutoJobs 2.1 external API and safe migration`）。`pwsh -NoProfile -File scripts/github_sync.ps1 -Action push`退出0，官方远端`https://github.com/tyfcdy-blip/autojobs.git`新建`codex/v2.1`；随后同脚本`-Action check`退出0，远端该分支摘要与本地HEAD完全相同，`git status --porcelain`为空。本段作为后续文档回执单独提交，不改变正式包、镜像或已验证源码。未合并main、未创建tag，不把推送称作CI或生产发布完成。247份暂存内容经独立读取扫描，166份演练JSON可解析，未发现完整令牌、私钥、敏感密文或私有配置文件；合成测试URL命中经人工以外的独立代码复核分类，未当作真实凭据。

AI自检有条件通过。下一门禁：操作者上传两文件执行check/apply/status后返回脱敏输出。

**Codex自检通过不等于开发自测确认、人工代码评审、CI验证或发布审批通过。**
