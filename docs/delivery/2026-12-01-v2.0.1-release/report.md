# 2.0.1 保留配置升级与Git交付

日期2026-12-01；模式全过程开发；等级L3（版本切换、数据库兼容与恢复），规则1.0.0。

## 一、任务闭环

用户本轮授权打包更新、补齐GitHub版本。基准`codex/v2.0` / `b75e99f44a8f02a2766ffa507a741e2ca8bb1aa2`；开始时2.0与2.0.1均未提交，保留并共同纳入本次交付，不虚构一个当时已经推送的2.0历史版本。本轮不合并main、不强推、不改生产配置或连接生产数据库。正式服务器执行仍由操作者上传包运行，真实上线状态以回执为准。

Git实际回执：源码及交付材料已提交为`629a0187983323d44c642f8df4e45db0ac8e60a0`（458文件），通过`pwsh -NoProfile -File scripts/github_sync.ps1 -Action push`推送成功，退出0；随后`-Action check`退出0，官方origin的`refs/heads/codex/v2.0`与该完整提交号相同。该提交累计包含2.0和2.0.1，不单独伪造2.0版本提交。最后的独立审查报告及本Git回执作为后续文档提交记录；完整分支以最终远端提交为准。

|工作包|实现/证据|结果|
|---|---|---|
|P201-01：已有2.0无迁移更新|upgrade_server.py、test_upgrade_server.py|新增0004→0004分支，不执行DDL、严格全部表/列/序列/设置摘要一致，不用migration_initial限制真实成员/令牌|
|P201-01：旧记录与代理承接|同上，新增11项测试|已完成proxy先status核验再继承after摘要；recovered重试验证原保护材料及旧首页后继承before摘要；不改初次安装记录|
|P201-02：正常更新与故障恢复|verify_v201_upgrade.py、rehearsal/normal-r1与failure-r1|两场景真实初装→1.1→2.0→2.0.1，实际成员/归属/个人与平台令牌保留；开放前故障恢复2.0，开放后心跳写入阻止退回，resume成功|
|P201-02D：1.1直接升级本版|verify_v201_direct_upgrade.py|真实0002→0004迁移、原配置/密码/设备身份/通知密文保留、实际备份恢复和HTTPS MCP26工具通过，退出0且清理成功|
|P201-03：打包|build_server_bundle.py、artifacts.json|22负载、外层SHA/LF、正常mtime、镜像与前端身份可核验，归档63,602,284字节|
|P201-04：复核与Git|independent-review.md、Git记录及最终回执|跨作者代码/测试/包复核；公开候选含7PNG实际检视；提交/推送完成状态以最终Git回执为准|

仅本轮新增升级路径与测试，复用已有发布框架；应用本体与已完成的2.0.1开发验证相同。没有数据库结构、依赖升级、权限规则变更，不触发财务/金额等无关门禁。旧0002迁移链保留其原防错库及同连接事务校验。

## 二、测试证据

升级联合回归**266通过、0失败、0跳过、退出0**（4.62秒），见[upgrade-tests.xml](upgrade-tests.xml)。跨作者另独立执行同266项通过，不重复累计。Ruff、格式、3.6语法与差异检查通过。

此前应用功能验证595项不重复通过，无失败/跳过，及实际前端构建、51份镜像源码核对见[功能报告](../2026-12-01-v2.0.1/report.md)。本轮实读当前源码对当时镜像hash相同，不重复运行未改变的全部业务测试；新增升级入口必须经过本轮真实演练。

演练环境为独占Linux容器、Python3.6.15宿主入口、Compose2.29.1、PostgreSQL17.11、Nginx1.31.1；生产已知Compose2.27.1、CentOS7主机尚未执行本轮，不能以容器冒充真实服务器。每场景专属网络/卷/随机端口；合成账号/任务/禁用机器人。真实数据库、迁移、备份恢复、HTTPS与MCP不Mock，故障仅在夹具命令边界注入，不修改候选包。共享本机试用数据库不参与。

前两场景分别退出0、passed=true、cleanup=true，无清理失败。真实2.0上先建普通成员、个人与平台令牌及归属任务，再更新；全部原配置、密文/密钥、会话、设备token、任务参数/定时/环境、ACL与历史备份保留。每场景包含6份37,751,520字节历史任务包，应用各192MiB资源限制；这是限定数据量验证，不承诺任意规模性能。原备份实际pg_restore到隔离库对照；使用`--no-owner --no-acl`，恢复内容/序列与备份一致，原库ACL未变、备份TOC保留授权和元数据，跨主机完整角色/授权恢复未验证。

第三条1.1直接更新2.0.1也退出0、passed=true、cleanup=true。三组124份脱敏JSON及各命令/退出码/harness与包摘要见[汇总](rehearsal/summary.json)和[演练报告](rehearsal-report.md)，夹具资源全部清理。没有把第三路线等同于已有2.0成员测试；成员/令牌保留由前两路线真实验证。

候选开放前注入validate失败，真实恢复原2.0；再次apply在新API启动后写真实心跳再故障，进入recovery_blocked并拒绝recover，resume保留该心跳完成2.0.1。随后通过原令牌的真实HTTPS MCP修改禁用合成机器人延迟到420秒并删除，未向真实群发消息；重复apply不重置这些新写入。共享PostgreSQL/Nginx未重启，其他项目路由与数据库哨兵保留。

实际主要命令（根目录）：

```powershell
$env:PYTHONUTF8='1'
uv run --project apps/backend --frozen pytest tests/integration/test_upgrade_server.py tests/integration/test_upgrade_probe.py tests/integration/test_upgrade_migration.py tests/integration/test_upgrade_nginx.py tests/integration/test_server_bundle.py tests/integration/test_install_nginx.py -q --junitxml=docs/delivery/2026-12-01-v2.0.1-release/upgrade-tests.xml
uv run --project apps/backend --frozen ruff check config/deploy/upgrade_server.py config/deploy/upgrade_nginx.py tests/integration/test_upgrade_server.py tests/integration/test_upgrade_nginx.py tests/integration/verify_v201_upgrade.py
python scripts/build_server_bundle.py --output data/tmp/v2-delivery/AutoJobs-Upgrade-2.0.1-20261201-r1 --image autojobs-server:2.0.1-20261201 --frontend-dir apps/frontend/dist
python scripts/check_project.py
git -c core.safecrlf=false diff --check
pwsh -NoProfile -File scripts/github_sync.ps1 -Action check
pwsh -NoProfile -File scripts/github_sync.ps1 -Action fetch
```

全部最终退出0。Windows PowerShell5首次无法解析UTF8无BOM同步脚本，改用项目可用的pwsh执行成功，没有改Git或系统代理，也未关闭TLS。脚本每次读取当前系统代理并固定官方origin。

暂存检查边界：初次`git diff --cached --check`纳入之前未跟踪的历史原始JUnit失败堆栈及Skill材料，报告旧XML尾空格和5份既有Skill末空行；这些是原始记录的非功能性P3，没有修改其原文或已验证Skill源摘要来制造检查通过。当前源码/配置/测试/脚本限定`git diff --cached --check -- apps config scripts tests project.config.json`退出0；不声称完整暂存空白检查无告警。最终Git暂存名单另核对，不含data/tmp、密钥、数据库或包文件。

真实演练CLI含`--old-bundle-dir data/tmp/AutoJobs-Server-20261123-Container-Test --v11-bundle-dir data/tmp/v11-delivery/AutoJobs-Upgrade-1.1.0-20261128-r5 --v2-bundle-dir data/tmp/v2-delivery/AutoJobs-Upgrade-2.0.0-20261201-r2 --bundle-dir data/tmp/v2-delivery/AutoJobs-Upgrade-2.0.1-20261201-r1 --evidence-dir <独占目录>`，通过backend Python执行`tests/integration/verify_v201_upgrade.py`，故障场景加`--failure`。精确命令、脚本与各包manifest SHA见各场景invocation.json；三条路线结果以[演练汇总](rehearsal/summary.json)为准。

## 三、交付与风险

交付包：`data/tmp/v2-delivery/AutoJobs-Upgrade-2.0.1-20261201-r1.tar.gz`；校验文件同目录`AutoJobs-Upgrade-2.0.1-20261201-r1.SHA256SUMS.txt`。

```text
90ba17957793083a67894ce1e3902bfa863d2c54a1cc51d07d7daaff149e9b1c
```

大小63,602,284字节。镜像`autojobs-server:2.0.1-20261201`、Linux amd64，ID和manifest校验见[artifacts.json](artifacts.json)。清单如实记录打包基准和dirty=true；后续Git提交不改变已验证包，不能把旧base_commit描述为包含所有新代码。压缩包、镜像、数据库和私有本机配置不纳入Git，Git纳入源码、Skill、说明与脱敏证据。

操作命令见[服务器指南](../../runbooks/v2.0.1-production-upgrade.md)。原安装目录和所有备份不可覆盖，活动任务阻断。2.0补丁路径开放前失败可恢复原程序，开放后有写则冻结并同包继续；1.1来源迁移开始后仍只允许前滚。不得整库覆盖或重新初始化账号/设备。回旧2.0程序后新延迟策略不再生效，不能把回退称为新功能保持。

无已知未关闭P0/P1。本轮新测试初次Lint unused变量已修复并全回归通过，没有修改应用逻辑来绕过门禁。真实CentOS7现场、真实群通知、Windows业务效果、生产备份灾难恢复、人工评审与最终验收仍未验证。自动发送前后刚好重连/外部在途无法撤回，渠道保存删除5秒等锁繁忙以及旧reconciling缺标记边界沿用[功能说明](../../runbooks/v2.0.1-notifications.md)。

## 四、质量状态

|项目|状态|
|---|---|
|Codex开发完成|是，兼容更新入口与包完成|
|计划/用例已生成|是，plan.md与上述追踪|
|自动化已执行|是，266联合用例与三组真实路线全部通过|
|人工验证已执行|本轮未执行|
|剩余未验证|实际生产执行/现场check及用户验收、真实通知、灾难恢复与CI|
|独立复核|见independent-review.md，跨作者AI复核不等于人工|
|CI通过|本轮未核验CI|
|开发最终确认|待用户验收|
|人工代码评审通过|未执行人工代码评审|
|允许发布|用户已授权打包更新；技术门禁与现场check共同约束，尚未宣称生产更新成功|

AI自检有条件通过；最终路线、Git推送和审查状态以本记录补充/最终回执为准。下一门禁为上传两文件、执行check/apply/status并核对脱敏输出。

**Codex自检通过不等于开发自测确认、人工代码评审、CI验证或发布审批通过。**
