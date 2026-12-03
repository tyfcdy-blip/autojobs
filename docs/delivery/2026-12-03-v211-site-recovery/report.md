# 2.1.1 r3：共享站点已确认变更的兼容更新交付

## 一、任务闭环

2026-12-03。模式：修复与复验；L3，涉及升级/恢复核心与共享生产配置保护。基准`776228c`，开工工作区干净。用户在只读检查后明确回复“按当前配置继续”，批准保留当前共享站点并制作兼容更新包；原服务器更新及GitHub同步授权继续有效。实施和用例矩阵见[plan.md](plan.md)。

服务器提供的实际证据：原2.1.0状态complete，原API/control持续运行；唯一变化为共享站点include引用列表。语法、AutoJobs唯一HTTPS入口与原首页一致性通过。当前站点摘要`807d5d6cf4b59353942803f11d96c8577b0ff0d7e0c362b54a63fb10d6066e10`，历史摘要`badad366a7aed9e0632be734b97a21bd168d68cd11ad7cc4abf7bdfe35c8de3f`。没有收集生产配置正文、密码、令牌或Webhook。

| 需求/工作包 | 实现 | 用例与结果 | 状态 |
| --- | --- | --- | --- |
| S1 显式接纳当前共享site | `upgrade_site.py`；精确SHA、原journal/包/备份/身份/首页绑定；只读完整Nginx图；独立私密回执 | 新模块31例Windows与真实Linux通过；错误pin/其它文件/记录或备份污染/未完成阶段/图漂移拒绝 | 完成 |
| S2 接入原升级/恢复编排 | `upgrade_server.py`、发行文件登记 | 14编排用例，真实原历史字节/默认拒绝/代理与迁移范围/恢复同包/阶段检查；真实完整链通过 | 完成 |
| S3 自有片段不变时真正no-op | `upgrade_nginx.py` | 原代理42例，含新增14例无写入/无reload/材料仍保护；真实worker PID不变、pending路由仍404 | 完成 |
| S4 真实故障与恢复 | `verify_shared_site_upgrade.py`，UUID独占Linux夹具 | 11项shared_site断言全部true；create故障恢复、同包无flag重试、原身份/配置/历史及隔离备份恢复通过 | 完成 |
| S5 工件/独立复核/Git | 构建器、指南、审查及回执 | 343项回归、31例Linux重复验证、42文件归档核对、独立证据复核通过；代码提交804a71e已推送 | 完成列明范围 |

实现边界：原安装状态、原journal、原备份不改。仅用内存副本调整被批准site的两个期望摘要，在新事务中保存原journal原始字节、当前site私密备份及绑定回执。新完成状态承接本次已验证基线。事务内在冻结/候选验证/开放API/启动调度等节点检查完整图；complete/recovered后继续检查不可变材料，不永久锁定其它项目include内容。恢复重试仅同包，并重新冻结/备份/比较。

本路径仅0005同schema、候选AutoJobs片段完全不变；不写片段、不重载Nginx，不顺带加载其它项目尚未发布的配置。默认仍严格拒绝未批准漂移，不接纳未知来源或未完成升级，无新增数据库迁移或业务权限变化。

## 二、测试证据

所有最终成功命令退出0。主线Windows八组**343通过/0失败/0跳过**；独立agent另跑同组343，属于复验，不重复累加。Linux模块**31通过/0失败/0错误/0跳过**是跨环境重复验证，不当作新增用例。真实完整升级演练单独记录，不用模拟计数替代。

| 命令/检查 | 实际结果 |
| --- | --- |
| `uv run --project apps/backend --frozen pytest tests/integration/test_upgrade_server.py tests/integration/test_upgrade_probe.py tests/integration/test_upgrade_nginx.py tests/integration/test_upgrade_migration.py tests/integration/test_server_bundle.py tests/integration/test_upgrade_site.py tests/integration/test_shared_site_orchestration.py tests/integration/test_install_nginx.py -q --junitxml=docs/delivery/2026-12-03-v211-site-recovery/upgrade-tests.xml` | 343/343，8.01秒，exit0；XML已保存 |
| 新模块Linux31组 | 真实Docker断网执行，不安装新依赖，严格POSIX600/700；完整argv、source/XML摘要及退出码见linux-receipt.json和linux-unit.xml |
| `uv run --project apps/backend --frozen ruff check config/deploy/upgrade_server.py config/deploy/upgrade_site.py config/deploy/upgrade_nginx.py scripts/build_server_bundle.py tests/integration/test_shared_site_orchestration.py tests/integration/test_upgrade_site.py tests/integration/test_upgrade_nginx.py tests/integration/verify_shared_site_upgrade.py` | exit0 |
| `python -m compileall -q config/deploy/upgrade_server.py config/deploy/upgrade_site.py config/deploy/upgrade_nginx.py scripts/build_server_bundle.py tests/integration/verify_shared_site_upgrade.py` | exit0；相关源码另由AST验证Python3.6语法 |
| `$env:PYTHONUTF8='1'; $env:VITE_BASE_PATH='/autojobs/'; pnpm --dir apps/frontend build` | exit0，106模块；仅刷新用户更新日志，原前端功能代码未改 |
| `python scripts/check_project.py`、`python scripts/build_document_center.py --check` | exit0；14个资料工件一致，模板检查不替代业务测试 |
| `docker tag autojobs-server:2.1.1-20261203-r2 autojobs-server:2.1.1-20261203-r3` | 复用已验证同版应用镜像；不可变ID与13项旧运行配置一致，无新增运行label |
| `python scripts/build_server_bundle.py --output data/tmp/v211-site-release/AutoJobs-Upgrade-2.1.1-20261203-r3 --image autojobs-server:2.1.1-20261203-r3 --frontend-dir apps/frontend/dist` | exit0，clean source804a71e |
| 目录/tar/manifest逐项检查 | 主线及独立agent各自核对41负载+manifest共42文件，所有长度/SHA、路径、类型、模式和时间戳通过；新增3份部署脚本与源码逐字节一致 |
| `python tests/integration/verify_document_site.py --evidence-dir docs/delivery/2026-12-03-v211-site-recovery` | exit0，真实Nginx静态前缀/资料/品牌/许可核对，独占容器清理完成 |
| 16MiB输入边界 | 实际文件及配置图大小在上限可读、+1字节拒绝；Docker边界模拟，仅检查有界输入，不声称吞吐压测；input-boundary.json |
| 真实共享site升级与故障演练 | 完整命令见rehearsal-report.md；总进程exit0，passed/cleanup=true，cleanup_failures为空，11项断言全部通过 |
| 主线及独立agent复核实际结果 | 公开summary与私有原始results完全一致；harness/候选manifest摘要匹配；备份ACL/数据库/注释元数据全true；UUID标签容器/网络/卷均无遗留 |
| `git -c core.safecrlf=false diff --check` | exit0 |

真实演练环境：Win11 Docker29.6.1，独占Linux runner Python3.6.15、Compose2.29.1、Nginx1.31.1、PostgreSQL17.11；可信夹具CA下真实HTTPS、合成账号/设备/配置、6个37,751,520字节历史任务包及扩展运行约束。没有访问本机验收库或生产数据库，没有真实Windows业务脚本/钉钉调用。

演练先真实构建至2.1.0；新增并重排已发布A/B include，再留下未reload的C include。新r3无flag/错SHA/.env漂移均拒绝。精确批准后注入候选compose create退出87，apply按预期退出1安全恢复旧程序；同包不带flag重试成功，原site/conf、历史journal原文、会话/设备/API/MCP令牌/任务定时参数/通知配置均保留。Nginx worker PID全程不变，C仍404，A/B及其它项目正常。重复apply、无flag status/check通过。真实pg_dump/pg_restore到隔离库核对表/序列/ACL元数据通过。未知图漂移等更广故障由单元/独立复核覆盖，不冒称全部在实机故障注入。

## 三、缺陷、修复与风险

- 原拦截按保护规则发生：共享site已变化，缺少显式承接新基线的路径。本轮保留默认拒绝，新增经用户确认的精确摘要机制；没有手改旧SHA、删除journal或回退其它项目配置。
- 测试首轮缺少探针传输文件及恢复首页字段导致6/1例失败，补齐测试前置数据后14例通过；未删断言或改生产逻辑来制造通过。Windows缺少POSIX权限能力，仅在Windows测试隔离该操作系统边界；真实Linux31例与完整Linux演练保留严格权限检查。
- 初次Lint遇导入排序、unused noqa及subprocess显式check要求，按项目默认规则修正测试结构/参数后通过，没有扩大忽略规则。harness一次命令引号调试错误已在其报告如实保留，非产品失败。
- 独立审查提出第二次代理计划可能变化的疑点；实际解析结构及7个真实文件场景验证，template改动会拒绝、CRLF等价仍no-op、snippet变化仍拒绝，排除当前P0/P1可达路径。未来可在计划副作用邻近处进一步显式集中no-op不变量，列为P3维护建议，本轮未为不可达分支扩大实现或重包。
- 无未关闭P0/P1。当前包验证来源为已完成2.1.0/0005并满足明确批准及原保护条件的现场。未来固定documents同名内容更新仍受既有资产保护，未在本轮另行改造。
- 生产未执行；生产Compose2.27.1与夹具2.29.1存在版本差异，实际业务/Windows端/钉钉、CI和人工代码专项评审未验证。Nginx图校验针对磁盘，本路径不reload，不能把检查图当作worker已加载的配置；真实pending路由案例已验证不会顺带发布。
- 完整图在切换窗口内有竞态保护，其它项目必须暂停改Nginx。若批准后又改变site/include、记录或备份，保持原门禁阻断；不能自动接受新变化。固定807…参数不能动态改成现场计算。
- 失败恢复只处理本次应用和自有片段，不以旧site或数据库备份覆盖现网。未知变化、新版业务写入、迁移/恢复未确认时保留现场按status/resume指引处理，不强制降级。用户授权范围内已完成本地开发/验证/工件和Git操作，服务器仍待用户现场执行与验收。

## 四、质量与交付状态

| 项目 | 状态 |
| --- | --- |
| Codex开发完成 | 是，本轮兼容修复、包和指引 |
| 测试计划/用例已生成 | 是，plan及对应专项用例/harness |
| 自动化测试已执行 | 是，343回归、Linux31重复验证、真实故障/恢复/幂等/备份演练通过 |
| 人工验证已执行 | 用户确认保留当前site；人工代码/业务验收未执行，AI自动化不代替人工 |
| 剩余未验证项 | 生产执行、真实业务/Windows/钉钉、生产Compose差异及未来资产来源 |
| 独立复核通过 | 是，源码、343复验、Linux回执、工件及真实演练原始证据已独立复核；有条件通过 |
| CI通过 | 未验证，不根据Git push推测 |
| 开发最终确认 | 待用户现场验收 |
| 人工代码评审通过 | 未执行人工专项评审 |
| 允许发布 | 用户已授权按当前配置继续，交付经验证r3工件供现场操作；本记录不代替人工专项评审或生产发布审批 |

AI自检：**有条件通过**，无未关闭P0/P1，存在P3建议及已披露环境/人工验证边界。下一门禁为现场维护窗口预检→更新→status及用户最终验收。

最终包`AutoJobs-Upgrade-2.1.1-20261203-r3.tar.gz`：64,141,483字节，SHA256`33c4bca0b01033ddb33afbfb4d59b28ea51d23069e3276a14f8f45d35e24ea30`，manifest`ddd8b12ce1cfbd868ac7488f599a89a4480f4b8ab85ed69d45c20d938f0f4643`。同目录LF校验文件一并交付。新目录不覆盖原r2或原安装目录；命令见[当前站点保留更新指南](../../runbooks/v2.1.1-shared-site-recovery.md)。

代码提交`804a71ec352e5712746c702a6e2cb1619d5c35b8`已通过`scripts/github_sync.ps1 -Action push`推送官方远端`https://github.com/tyfcdy-blip/autojobs.git`的`codex/v2.1.1`，退出0；本最终验证记录单独提交和推送，最终HEAD在对话回执核对。不合并main、不创建tag，不发布真实秘密或私有恢复材料。

**Codex自检通过不等于开发自测确认、人工代码评审、CI验证或发布审批通过。**
