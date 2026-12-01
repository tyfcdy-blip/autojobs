# AutoJobs 2.0 保留配置升级包交付记录

日期：2026-12-01。模式：全过程开发。等级：L3（数据库迁移、权限兼容、共享服务与恢复）。规则版本1.0.0。

## 一、任务闭环

**2.0升级包和本地验证完成，服务器尚未执行本轮升级。** 用户已要求开始升级；本轮准备可执行的保留配置升级包，未直接连接生产数据库、修改生产账号或发送真实钉钉消息。

Git基准为 `codex/v2.0` / `b75e99f44a8f02a2766ffa507a741e2ca8bb1aa2`。此前2.0 MCP、账号权限、前端和Skill改动均为现有未提交内容，本轮保留并纳入实际构建；本轮未commit/push/merge/tag。清单明确记录工作区不干净，基准提交不冒充已经包含全部产物。生产已知回执为1.1 complete。

本轮修改范围：`config/deploy/upgrade_server.py`、`upgrade_support.py`、`upgrade_probe.py`、新增`upgrade_nginx.py`、`UPGRADE.md`；`scripts/build_server_bundle.py`登记新helper；后端`migrations/env.py`增加复用已校验连接的迁移分支；对应升级、代理、迁移连接测试及真实演练程序，另有说明和文档导航。已有2.0业务行为未在本轮另行改写。

| 需求/工作包 | 实现与用例 | 实际结果 | 状态 |
| --- | --- | --- | --- |
| V2UP-01：从已完成1.1继续升级 | upgrade_server/support；test_upgrade_server；三场景真实1.1→2.0 | 沿用真实当前镜像/override，上一journal和12份历史材料摘要保留，重复apply不改变新数据；活动轮次阻断 | 完成 |
| V2UP-02：旧配置和数据库完整性 | upgrade_probe；test_upgrade_probe/migration；backend迁移连接测试 | 13张原表全部旧列、序列和设置核对；新增字段初态单独检查；原通知密文仍可解密 | 完成 |
| V2UP-03：MCP代理与共享服务 | upgrade_nginx；28项代理用例及44项旧解析回归；真实HTTPS | 精确MCP路由生效，未知修改拒绝覆盖；共享PG/Nginx容器未重启，其他项目路由和库保留 | 完成 |
| V2UP-04：兼容与恢复 | verify_v2_upgrade.py；normal-r2 | 原密码、会话、设备令牌、任务/参数/环境/定时保留，MCP25工具可发现且真实调用成功；实际pg_restore恢复到隔离库 | 完成 |
| V2UP-05：迁移后失败 | failure-r2 | 注入故障命中，实际schema0004，服务冻结；recover拒绝旧版接管；同包resume完成，原备份保留 | 完成 |
| V2UP-05：错库保护 | target-change-r2 | 真实迁移子进程拒绝配置漂移，源仍0002，错误目标库public表/序列数为0；恢复原配置后resume完成 | 完成 |
| V2UP-06：构建与交付 | Docker、前端构建、build_server_bundle、白名单/清单测试 | Linux amd64、当前2.0和0004 head；镜像51份Python源码与工作区相同；22负载及归档摘要一致 | 完成 |
| V2UP-07：独立复核 | independent-review及proxy-independent-review | 发现的P1/P2均修复并复验；两份跨作者复核均通过本地技术门禁 | 完成 |

计划、前置与验收边界见 [plan.md](plan.md)。操作步骤见 [服务器升级指南](../../runbooks/v2.0-production-upgrade.md)。

## 二、测试证据

环境：Windows11开发机，Python3.12；独占PostgreSQL17.12用于后端测试。三组完整演练各自独占Linux容器、网络和卷，宿主入口使用真实Python3.6.15，Docker Compose2.29.1、PostgreSQL17.11、Nginx1.31.1；实际原安装镜像→真实1.1 r5包→本轮r2包。生产用户提供的Compose为2.27.1、宿主为CentOS7，未在该实际主机执行本轮命令。

所有账号/设备/任务与通知素材为合成资料，机器人禁用。每场景含6份合计37,751,520字节历史脚本包，在API/control各192MiB限制下完成摘要、迁移及恢复。此项是限定规模验证，不代表任意生产规模性能承诺。后端用例使用独立schema。单测隔离Docker/HTTP等边界；三场景使用真实Docker、数据库迁移、事务、备份恢复和HTTPS，不用Mock代替核心迁移。故障由独占夹具Docker包装程序注入，未修改交付包。

| 最终验证集（重复复验不累计） | 通过 | 失败 | 跳过 | 退出码与证据 |
| --- | ---: | ---: | ---: | --- |
| 后端全量，含PG事务、权限/并发、真实HTTPS/代理/浏览器 | 247 | 0 | 0 | 0；[backend-tests.xml](backend-tests.xml)，命令报告164.71秒 |
| 升级状态机/迁移保护/探针/代理/旧代理解析/打包 | 255 | 0 | 0 | 0；[upgrade-tests.xml](upgrade-tests.xml) |
| MCP工具 | 98 | 0 | 0 | 0；[mcp-tests.xml](mcp-tests.xml) |
| Skill分发和独立项目流程 | 37 | 0 | 0 | 0；[skill-tests.xml](skill-tests.xml) |
| Vue组件 | 162 | 0 | 0 | 0；14文件，[frontend-build.json](frontend-build.json)记录实际工具输出摘要 |
| 模板工具unittest | 24 | 0 | 3 | 0；本轮工具输出；3项是Windows符号链接能力条件 |
| 合计 | **823** | **0** | **3** | 不累计针对性重复测试、独立审查重跑或三组系统演练 |

三组系统演练分别退出0、`passed=true`、`cleanup=true`，无清理失败；见[汇总](rehearsal/summary.json)、[正常](rehearsal/normal-r2/results.json)、[迁移后故障](rehearsal/failure-r2/migration-failure-resume.json)、[错库拒绝](rehearsal/target-change-r2/migration-target-change.json)。原密码、旧会话及设备心跳使用真实服务验证；未运行两台现场Windows执行电脑的完整业务脚本。

恢复边界：隔离库的`pg_restore`使用`--no-owner --no-acl`，实际验证表内容与序列恢复；原库ACL未变、备份目录包含ACL/所有者材料另有核验，但不把它解释为跨主机角色及授权已完整恢复。Nginx的正常热重载已在三场景真实执行，配置检查/重载故障后的自动还原仅在隔离进程边界的单测中验证。详见[演练报告](rehearsal-report.md)。

实际主要命令（仓库根目录，秘密只从忽略目录注入，不展示原文）：

```powershell
$env:PYTHONUTF8='1'
$env:AUTOJOBS_TEST_DATABASE_URL=(Get-Content data/tmp/v2-production-build/test-database.json -Raw | ConvertFrom-Json).url
$env:AUTOJOBS_TEST_DOCKER_MCP='1'
$env:AUTOJOBS_ACCOUNT_UI_EVIDENCE=(Join-Path (Get-Location) 'data/tmp/v2-production-build/account-ui')
$env:AUTOJOBS_MCP_UI_EVIDENCE=(Join-Path (Get-Location) 'data/tmp/v2-production-build/mcp-ui')
uv run --project apps/backend --frozen pytest apps/backend/tests -q --tb=short --junitxml=docs/delivery/2026-12-01-v2-production-upgrade/backend-tests.xml
uv run --project apps/backend --frozen pytest tests/integration/test_upgrade_server.py tests/integration/test_upgrade_probe.py tests/integration/test_upgrade_migration.py tests/integration/test_upgrade_nginx.py tests/integration/test_server_bundle.py tests/integration/test_install_nginx.py -q --junitxml=docs/delivery/2026-12-01-v2-production-upgrade/upgrade-tests.xml
uv run --project apps/mcp --frozen pytest apps/mcp/tests -q --junitxml=docs/delivery/2026-12-01-v2-production-upgrade/mcp-tests.xml
uv run --project apps/backend --frozen pytest tests/integration/test_mcp_bundle.py -q -W error::pytest.PytestUnhandledThreadExceptionWarning --junitxml=docs/delivery/2026-12-01-v2-production-upgrade/skill-tests.xml
pnpm --dir apps/frontend typecheck
pnpm --dir apps/frontend test
$env:VITE_BASE_PATH='/autojobs/'
pnpm --dir apps/frontend build
uv run --project apps/backend --frozen mypy apps/backend/src
uv run --project apps/backend --frozen ruff check apps/backend/src apps/backend/tests
python scripts/check_project.py
python -m unittest discover -s tests/unit -v
python -m compileall -q scripts tests config/deploy
git -c core.safecrlf=false diff --check
docker build --platform linux/amd64 -f config/deploy/Dockerfile.backend -t autojobs-server:2.0.0-20261201-r2 .
python scripts/build_server_bundle.py --output data/tmp/v2-delivery/AutoJobs-Upgrade-2.0.0-20261201-r2 --image autojobs-server:2.0.0-20261201-r2 --frontend-dir apps/frontend/dist
```

以上验证、构建及打包最终退出0；Mypy42个源码文件无问题。升级脚本/测试限定Ruff检查也退出0。后端测试专用容器已按ID与所有权标签核验后清理，[清理记录](backend-cleanup.json)；原本机试用环境保留。私有测试数据库文件中的连接已失效，不应用来连接其他环境。

三次系统演练命令均记录在各场景的`invocation.json`，命令结构如下，正常场景无额外标志，另两场景分别添加`--migration-failure`或`--migration-target-change`并使用各自证据目录：

```powershell
apps/backend/.venv/Scripts/python.exe tests/integration/verify_v2_upgrade.py --old-bundle-dir data/tmp/AutoJobs-Server-20261123-Container-Test --v11-bundle-dir data/tmp/v11-delivery/AutoJobs-Upgrade-1.1.0-20261128-r5 --bundle-dir data/tmp/v2-delivery/AutoJobs-Upgrade-2.0.0-20261201-r2 --evidence-dir data/tmp/v2-production-rehearsal-normal-r2
```

使用Container-Test原包是因为它保留了原20261123镜像/全部清单材料，并带当时Python3.6引导修复；没有改写历史包。三场景相同harness SHA256为`980be0351cf8aebd2867d8d319344754eb026b1810de6354971c9bdeaefc3f67`。

## 三、问题风险与交付物

- P1-01：迁移子进程原先未绑定冻结时数据库身份，配置竞态可导致误迁移。已改为单Settings、设置/环境摘要核验、同一连接核验数据库/用户/安装注释、同事务执行固定0004迁移；真实错库演练证明无DDL误写。
- P2-01：中断恢复原先可能在核验容器运行参数前重建覆盖现场。已在stop/create前验证来源、镜像和完整runtime，支持本事务旧/新版混合状态，拒绝外部变化；新增边界用例及三场景恢复通过。
- 验证过程另修正了两处测试注释的Ruff冗余抑制。第一次Skill重跑因未设`PYTHONUTF8`产生Windows子进程解码警告；明确UTF8后以线程警告视为错误重跑37项通过。一次交付核对辅助命令误用`Path.with_suffix`截短带点版本文件名，未改动产物；改为完整文件名后摘要核对成功。这些不是生产业务修复。
- 无未关闭P0/P1。真实服务器的当前磁盘/配置/证书、CentOS7内核及Compose2.27.1、两台Windows现场业务、真实钉钉送达和人工验收未验证。中台维护跨过定时时点仍按原队列等待期限处理，不承诺零漏跑。
- 迁移开始后禁止自动换旧镜像或覆盖数据库，只允许同包继续；备份恢复已在独立库验证，但真实灾难恢复需结合新增数据决定。保护共享站点时，未知现场变化会拒绝，不能删配置绕过。

最终交付：`data/tmp/v2-delivery/AutoJobs-Upgrade-2.0.0-20261201-r2.tar.gz`，**63,596,866字节**；同目录`.SHA256SUMS.txt`为UTF8/LF。压缩包SHA256：

```text
38137e8cca8d1824c46ff0d0f0ab23536522b29c7f69582c6d4776c20685ff93
```

镜像为`autojobs-server:2.0.0-20261201-r2`，不可变ID与51份源码摘要见[container-build.json](container-build.json)；清单及文件摘要见[artifacts.json](artifacts.json)。仅r2为本轮交付，rc1用于早期演练，不得用作最终升级包。Skill沿用已验证的`data/tmp/skill-onboarding-release-03/AutoJobs-MCP-Skill-2.0.0.zip`，无需安装到执行电脑。

## 四、质量状态与下一门禁

| 项目 | 当前状态 |
| --- | --- |
| Codex开发完成 | 是，当前2.0升级包已构建 |
| 测试计划/用例已生成 | 是，计划及用例对应上表 |
| 自动化测试已执行 | 是，823通过/0失败/3平台条件跳过，三组完整演练通过 |
| 人工验证已执行 | 本轮未执行；不把代理或自动化当成人工 |
| 剩余未验证项 | 实际服务器预检与执行、现场业务及真实通知、最终用户验收 |
| 独立复核通过 | 是；[升级链路复核](independent-review.md)及[代理与演练复核](proxy-independent-review.md)；不等于人工评审 |
| CI通过 | 本轮未运行CI |
| 开发最终确认 | 待用户最终确认 |
| 人工代码评审通过 | 未执行人工代码评审 |
| 允许发布 | 用户已授权升级；本地技术门禁完成，实际部署仍受现场check和操作结果约束，未宣称已发布 |

AI自检：**有条件通过**，无已知未关闭P0/P1，本地升级和恢复证据齐全，剩余为上述现场/人工/CI边界。下一门禁：用户上传最终两个文件，执行check/apply/status，返回脱敏回执后核对生产与业务结果。

**Codex自检通过不等于开发自测确认、人工代码评审、CI验证或发布审批通过。**
