# 2.0 r2 真实连续升级隔离演练

模式：全过程开发；等级：L3。基准为 `codex/v2.0`、`b75e99f44a8f02a2766ffa507a741e2ca8bb1aa2`。本工作包只新增 `tests/integration/verify_v2_upgrade.py` 及本目录证据，未修改旧验收脚本、生产代码或现有本机数据库。

最终 r2 的三个完整场景全部退出 0：通过 3、失败 0、跳过 0；各场景 `passed=true`、`cleanup=true`、`cleanup_failures=[]`。原始命令、交付包 manifest 摘要、验收代码摘要及场景证据见 [rehearsal/summary.json](rehearsal/summary.json)。106 份 JSON 为脱敏执行记录，无连接串、Bearer 令牌或机器人密钥原文。

## 真实输入及边界

- 初装：`data/tmp/AutoJobs-Server-20261123-Container-Test`。它的 manifest、镜像和全部清单条目与真实 `AutoJobs-Server-20261123-Installer-v2` 完全一致；额外包含此前验证过的 Python 3.6 容器引导入口。`install_container.py` 与 1.1 r5 中同文件的 SHA256 相同。旧包未修改。
- 中间版本：`data/tmp/v11-delivery/AutoJobs-Upgrade-1.1.0-20261128-r5`，每次均实际执行升级到 `complete`，没有手工伪造 journal。
- 最终候选：`data/tmp/v2-delivery/AutoJobs-Upgrade-2.0.0-20261201-r2`；实际运行镜像与 manifest 的 image ID 一致。
- Win11 本地驱动现有后端虚拟环境；独占 Linux Docker 夹具中的升级宿主为 Python 3.6.15，Compose 2.29.1、PostgreSQL 17.11、Nginx 1.31.1。
- 每次独占随机标记的容器、网络、数据卷和端口；清理前检查归属。结束后 Docker 仅剩原有 `autojobs-m1a-local-postgres-1`，未操作它。
- 数据均为合成：两个账号、两个任务、六份合计 37,751,520 字节的历史任务包、一个已配对设备、一个禁用的加签机器人、独立数据库 ACL。没有实际发送钉钉、执行业务脚本或连接生产系统。

## 需求与实际结果

| 用例 | 实际执行与证据 | 结果 |
| --- | --- | --- |
| V2UP-04 正常连续升级 | 初装→真实 1.1 r5 complete→2.0 r2 complete；原 1.1 override 被继承，previous journal 完整相等，12 份历史备份文件摘要不变 | 通过 |
| V2UP-04 数据兼容 | 13 张原表的全部旧字段投影、序列、环境及设置摘要相同；两个账号的原密码、旧会话、设备令牌、任务参数/定时/环境/未知字段、通知密文与密钥保留；ACL 不变 | 三场景通过 |
| V2UP-04 迁移结果 | 0002_platform→0004_account_ownership；迁移初始角色/启用状态/任务归属验证通过；验证两个任务、一个通知渠道和两个未知任务字段 | 三场景通过 |
| V2UP-04 公开入口 | 自签夹具 CA 正常校验的 HTTPS Nginx 路径；无 MCP 令牌返回 401，有令牌返回 200，可发现 25 个工具并成功调用 list_tasks；前端文件摘要等于候选清单 | 三场景通过 |
| V2UP-05 活动轮次 | 在真实 1.1 创建 queued 轮次，2.0 apply 被拒绝且上一轮完整 journal 未改变；取消后继续 | 三场景通过 |
| V2UP-05 迁移后故障 | 实际迁移到 0004 后注入一次验证命令失败；进入 migration_blocked，API/control 均停止；recover 仍拒绝降级；resume 到 complete，原 frozen 基准未覆盖 | 通过，见 [故障回执](rehearsal/failure-r2/migration-failure-resume.json) |
| V2UP-05 错库拒绝 | 命名迁移子进程启动前，临时把夹具 `.env.shared` 指向本次独占空库；真实子进程返回 MIGRATION_SETTINGS_CHANGED；源库仍 0002，错误目标 public 表/序列计数 0；恢复原配置字节后 resume 成功 | 通过，见 [错库回执](rehearsal/target-change-r2/migration-target-change.json) |
| V2UP-05 备份恢复 | 真实 pg_dump 归档恢复到同夹具的独立新数据库，逐表与 sequence 摘要对照相等；归档保留 ACL、数据库及数据库 comment 元数据 | 三场景通过 |
| V2UP-05 共享环境 | PostgreSQL、Nginx 容器 ID 与 StartedAt 不变；其他项目网页、API 和 sentinel 数据不变；只有 AutoJobs Nginx 片段按升级计划补充 MCP 路由 | 三场景通过 |
| V2UP-05 幂等 | 升级开放后实际创建新 MCP 令牌，再次 apply/status 成功，不重新迁移或覆盖新数据 | 三场景通过 |

备份验证恢复时使用 `--no-owner --no-acl` 在隔离目标库对照业务表和序列；ACL 的保留由归档 TOC 检查及原应用库 ACL 不变共同验证，没有把隔离目标库 ACL 恢复冒充为已验证。

## 命令和复现

三场景完整实际命令及退出码均在 [summary.json](rehearsal/summary.json)；每次 upgrade check/apply/recover/resume/status 的命令和退出码保留在各场景的 `upgrade-*-command.json`。故障场景内部预期的非零退出不是测试失败。

```text
apps/backend/.venv/Scripts/python.exe tests/integration/verify_v2_upgrade.py --old-bundle-dir data/tmp/AutoJobs-Server-20261123-Container-Test --v11-bundle-dir data/tmp/v11-delivery/AutoJobs-Upgrade-1.1.0-20261128-r5 --bundle-dir data/tmp/v2-delivery/AutoJobs-Upgrade-2.0.0-20261201-r2 --evidence-dir data/tmp/v2-production-rehearsal-normal-r2
apps/backend/.venv/Scripts/python.exe tests/integration/verify_v2_upgrade.py --old-bundle-dir data/tmp/AutoJobs-Server-20261123-Container-Test --v11-bundle-dir data/tmp/v11-delivery/AutoJobs-Upgrade-1.1.0-20261128-r5 --bundle-dir data/tmp/v2-delivery/AutoJobs-Upgrade-2.0.0-20261201-r2 --evidence-dir data/tmp/v2-production-rehearsal-failure-r2 --migration-failure
apps/backend/.venv/Scripts/python.exe tests/integration/verify_v2_upgrade.py --old-bundle-dir data/tmp/AutoJobs-Server-20261123-Container-Test --v11-bundle-dir data/tmp/v11-delivery/AutoJobs-Upgrade-1.1.0-20261128-r5 --bundle-dir data/tmp/v2-delivery/AutoJobs-Upgrade-2.0.0-20261201-r2 --evidence-dir data/tmp/v2-production-rehearsal-target-change-r2 --migration-target-change
```

复现时必须改用新的 evidence 目录，脚本主动拒绝覆盖已有证据。静态检查为 `ruff check`、`py_compile`、`git diff --check`；命令和真实退出码见 [静态证据](rehearsal/static-checks.json)。动态生成的错库注入包装器另外通过了 Python 3.6 语法解析。

rc1 的正常演练也曾退出 0，证据保留于 `data/tmp/v2-production-rehearsal-normal-01`；其后发现并修复迁移上下文竞态，最终验收以上述 r2 三场景为准，不用 rc1 结果替代最终回归。

## 质量边界

本工作包开发完成；计划/用例已生成；自动化静态及真实 Docker 集成已执行并通过。人工验证、独立代码复核、CI、开发最终确认、人工代码评审和生产发布均不由本演练推定。真实群送达、真实业务任务、整机重启/锁屏、生产版本现场差异和生产实际执行未验证。

本地演练自检通过，未发现未关闭的本工作包 P0/P1。独立复核和其他工作包结果由主任务另行汇总；本报告不授权生产发布。Codex 自检通过不等于开发自测确认、人工代码评审、CI 验证或发布审批通过。
