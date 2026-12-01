# 2.0.1 独占 Docker 升级演练

日期2026-12-01。此记录由演练执行者编写，不是生产回执或人工评审。仅新增验收脚本和脱敏证据，没有修改升级器或候选包。

## 已执行场景

1. `normal-r1`：真实旧安装→1.1 r5→2.0 r2 complete→创建成员账号、成员任务及个人/平台MCP令牌→2.0.1同schema升级。
2. `failure-r1`：同上，先注入候选校验命令故障，确认恢复真实2.0；再在新版API启动后真实写入新心跳、使启动命令失败，确认`recovery_blocked`拒绝降级，`recover`保持阻断，同包`resume`完成并保留心跳。

两场景完整命令在各自[invocation](rehearsal/normal-r1/invocation.json)及[故障invocation](rehearsal/failure-r1/invocation.json)中；实际终端退出码均0，`passed=true`、`cleanup=true`、无清理失败。[汇总](rehearsal/summary.json)含包清单与harness摘要。故意注入的子命令失败以非零作为预期断言，不计为升级成功；最终恢复及正常完成有独立回执。

```powershell
$env:PYTHONUTF8='1'
apps/backend/.venv/Scripts/python.exe tests/integration/verify_v201_upgrade.py --old-bundle-dir data/tmp/AutoJobs-Server-20261123-Container-Test --v11-bundle-dir data/tmp/v11-delivery/AutoJobs-Upgrade-1.1.0-20261128-r5 --v2-bundle-dir data/tmp/v2-delivery/AutoJobs-Upgrade-2.0.0-20261201-r2 --bundle-dir data/tmp/v2-delivery/AutoJobs-Upgrade-2.0.1-20261201-r1 --evidence-dir data/tmp/v201-release-normal-r1
apps/backend/.venv/Scripts/python.exe tests/integration/verify_v201_upgrade.py --old-bundle-dir data/tmp/AutoJobs-Server-20261123-Container-Test --v11-bundle-dir data/tmp/v11-delivery/AutoJobs-Upgrade-1.1.0-20261128-r5 --v2-bundle-dir data/tmp/v2-delivery/AutoJobs-Upgrade-2.0.0-20261201-r2 --bundle-dir data/tmp/v2-delivery/AutoJobs-Upgrade-2.0.1-20261201-r1 --evidence-dir data/tmp/v201-release-failure-r1 --failure
```

## 核验内容

- 原成员、管理员、密码、会话、个人/平台令牌、成员任务归属、所有旧任务/参数/定时/环境、渠道密文与密钥、完整环境变量及Compose资源限制保留。正常patch前后所有表（含mcp_tokens）与序列摘要严格一致；`migration_initial=false`合法通过，不要求真实平台恢复成刚迁移的初态。
- schema始终`0004_account_ownership`，patch没有执行DDL，记录没有`migration_started`。
- 真实HTTPS MCP成员令牌仍可查询本人任务，平台令牌可将禁用合成渠道的等待设为420秒并删除，未发送真实钉钉消息。
- 原配置文件字节、此前完整journal和备份摘要保留；新数据写入后重复apply仍幂等，未覆盖数据或重新配对。
- 最新数据库备份实际恢复到本夹具另建库，全表及序列摘要对照通过。恢复命令使用`--no-owner --no-acl`，因此此项证明数据/序列恢复；备份TOC包含ACL与数据库注释，原库ACL未变，但不声称跨主机角色/授权已完整恢复。
- 共享Nginx/PostgreSQL容器身份与启动时间未变；原其他项目网页、API、sentinel数据库保持。所有资源由原安装夹具核所有权后清理，没有操作本地试用库或生产。

## 环境及验证边界

真实Linux容器中的Python3.6.15、Docker Compose2.29.1、PostgreSQL17.11、Nginx1.31.1，合成账号/机器人/任务。每场景含6份合计37,751,520字节历史脚本包，API/control各192MiB限制。夹具是真实Docker/迁移/代理/TLS/备份，不模拟核心状态机；故障通过独占runner命令包装器注入，不改候选。

Ruff检查、格式检查、py_compile、限定Git差异检查均退出0。实际执行主脚本SHA256为`9035931da4502df00afb07e6be6cd19ca085940b519969a1539c7bedb464a938`；r1清单SHA256为`f143f62b50a24a9fbeaab73ec92313a2afeee166203ebfee10010fff67191735`，证据绑定一致。

真实服务器的CentOS7/Compose2.27.1、生产账号/磁盘/证书与现场Windows脚本、真实群送达、人工验收、CI和生产发布未验证。独立审查须由主线跨作者核证，不把本执行记录称为独立审查。

## 1.1 直接升级补充

另新增`verify_v201_direct_upgrade.py`，复用原V2完整迁移流程验证1.1直接到本轮2.0.1。实际退出0、passed=true、cleanup=true，无清理失败，见[结果](rehearsal/direct-r1/results.json)、[执行命令](rehearsal/direct-r1/invocation.json)。迁移从0002到0004，严格旧投影与新增初态校验、真实备份恢复、旧密码/会话/设备令牌/任务/定时/环境/通知密文及密钥、原其他项目均通过；HTTPS工具列表精确26，旧渠道读取默认300秒通过。没有把两项同schema场景替代该实际迁移证据。

```powershell
$env:PYTHONUTF8='1'
apps/backend/.venv/Scripts/python.exe tests/integration/verify_v201_direct_upgrade.py --old-bundle-dir data/tmp/AutoJobs-Server-20261123-Container-Test --v11-bundle-dir data/tmp/v11-delivery/AutoJobs-Upgrade-1.1.0-20261128-r5 --bundle-dir data/tmp/v2-delivery/AutoJobs-Upgrade-2.0.1-20261201-r1 --evidence-dir data/tmp/v201-release-direct-r1
```

三场景共124份脱敏JSON证据，各自harness与包清单绑定见汇总；真实资源清理后`docker ps`仅剩原本机`autojobs-m1a-local-postgres-1`。两份新增harness的Ruff与py_compile最终均退出0。
