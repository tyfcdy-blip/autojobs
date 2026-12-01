# 2.0 本地启动与演示数据独立复核

日期：2026-12-01，Asia/Shanghai；09:23完成最终记录复核。模式：独立审查；等级：L3。基准：`codex/v2.0`、`b75e99f44a8f02a2766ffa507a741e2ca8bb1aa2`及既有未提交2.0实现。本审查只写本文件，不修改业务、启动或停止服务，不发送写请求，不连接数据库执行SQL，不读取账号文件、数据库连接配置或DPAPI身份原文，不提交/推送。

## 任务闭环

结论：**本轮本地交付有条件通过，无未关闭P0/P1。** 已复核7个演示任务、8轮真实运行结果、旧表迁移摘要、实际CSV文件及收尾状态。未发现本轮触达生产的证据；主线与独立只读检查均指向本机服务。一次性seed脚本的故障清理局限见P2记录，不应作为可反复执行的通用初始化工具。

| 任务点 | 实现与证据 | 独立复核结果 |
| --- | --- | --- |
| 本地环境范围 | `prepare_local.py:19` 固定核验127.0.0.1:54329、数据库autojobs_dev、账号autojobs_local；`seed.py:20` 固定本地5173，HTTPX禁用环境代理 | 独立检查Docker endpoint为本机named pipe；PostgreSQL容器Compose标签指向本仓库compose.dev.yml，只发布127.0.0.1:54329；8000和5173也只监听127.0.0.1 |
| 备份与迁移 | `prepare_local.py:24`、`:40`、`:47`；`migration-evidence.json` | 0002升级至0003；12张旧表行数与内容摘要一致，包含2账号、2设备、14任务、15版本、24运行及原通知记录。独立重算82548字节备份SHA256与记录相等 |
| 原执行端继续连接 | `scripts/start_local.ps1:91` 复用原state-dir；`cloud-status.json`、`worker.json`和handoff | 独立只读看到server_url为127.0.0.1:8000、connected、worker online；主线另外核验DPAPI注册地址，本审查未读取身份原文 |
| 真实参数与文件 | `seed.py`、`evidence.json`、`outputs/verified-merge.csv` | 合并2份合成CSV，实际输出4行，数量12+8+5+10=35；脚本拒绝覆盖已有文件。仅操作本轮data/tmp/v2-local-review目录 |
| 运行与控制 | `evidence.json`的8轮记录 | 4成功、2预期失败、1取消、1停止；其中包括环境检查及真实schedule来源轮次。seed通过业务接口和MCP发起，不伪造Agent事件 |
| 定时配置收尾 | `handoff-state.json` | 仅“每小时汇总”启用 `0 * * * *`；另外6任务禁用；每日09:00/18:00配置保留但暂停。分钟级测试计划没有遗留 |
| MCP权限与撤销 | `seed.py:48`、`:165`；handoff | 25工具可发现，演示令牌撤销后HTTP401；两枚演示令牌最终均撤销。未将完整令牌写入本报告或上述证据 |
| UI与当前状态 | `ui-review.cjs`、`ui-evidence.json`及handoff | 12项页面检查通过，pageErrors为空；另一个原浏览器脚本核验令牌隐藏/撤销/移动布局。交接快照中5类在途均0，原设备在线空闲 |

`scripts/start_local.ps1`、`scripts/stop_local.ps1`本轮无源码差异。启动器拒绝已有监听和仍存活的登记进程；停止器校验PID、启动时间、执行文件后按control/agent/frontend/backend顺序停止该进程树，保留数据库。上述复核不等同于再次执行启动/停止，也不建议在有真实任务运行时直接强停。

已再读主线最终 `report.md` 和新增 `docs/runbooks/v2.0-local-acceptance.md`，陈述与本次证据相符，明确每小时计划继续运行、输出文件拒绝覆盖、两轮失败为预期，以及备份/生产验证边界。另独立重算上一轮 `source-sha256.json` 中51个文件，全部一致，支持本轮未改业务实现的结论。

## 测试证据

本审查实际执行的是只读文件、代码、进程/端口与Docker元信息检查；没有重跑seed、迁移或浏览器写操作。以下命令均退出0：

```text
git diff -- scripts/start_local.ps1 scripts/stop_local.ps1
git check-ignore data/tmp/v2-local-review/before-v2.dump data/tmp/v2-local-review/evidence.json data/tmp/v2-local-review/seed.py data/tmp/local-access.json
docker context show
docker context inspect desktop-linux --format '{{json .Endpoints.docker.Host}}'
docker inspect --format '{{json .State.Status}} {{json .Config.Labels}} {{json .NetworkSettings.Ports}}' autojobs-m1a-local-postgres-1
Get-NetTCPConnection -State Listen -LocalPort 8000,5173
```

另用 `apps/backend/.venv/Scripts/python.exe -B -` 执行内存只读脚本，解析JSON、汇总8轮终态并重算备份及51个源码文件的SHA256，退出0；实际读取输出CSV确认内容。完整备份及私密配置都位于Git忽略目录，独立 `Get-Acl` 检查本次证据目录仅当前Windows用户拥有显式FullControl权限。主线执行结果与本审查独立执行部分已区分，不能把主线8轮运行声称为本审查再次运行。

复核的备份SHA256：`d677910446e9662998bc96a1c527d282c3f50a672ae737de271ae80c51f620d9`。

| 证据文件（data/tmp/v2-local-review下） | 读取时SHA256 |
| --- | --- |
| migration-evidence.json | `c4e56b8dd91ec1e267a31fd7ec5630c5ede96d244d3e153c8f094308f42b8a50` |
| evidence.json | `eb5c6bef7fc9b52bcd9e456c5689945400908abdffc9ed8b3fbdb712014338ff` |
| handoff-state.json | `09342578575a244bc81cc05cf238a092c25ce1f59d868131db378616fe46ffb7` |
| ui-evidence.json | `9527d8bba99b3e7b164afa24e38a1d1471cd15f7b3ed1681fbbbf4b5acfcdeda` |

交接快照生成于本地09:20左右，不是永远不变的状态。每小时计划继续开启时会产生后续运行记录；应向使用者明确这一点。用户可在任务管理暂停后续定时。

## 问题、风险与边界

| 等级 | 位置及触发条件 | 处理与状态 |
| --- | --- | --- |
| P2，非产品脚本局限 | 一次性 `data/tmp/v2-local-review/seed.py:145` 临时启用每分钟Cron；`:165` 的finally仅撤销令牌。若在改回每小时之前异常退出，会留下每分钟计划；停止流程中断也不能只依赖令牌撤销清理任务 | 已立即告知主线。最终GET读回证据确认本轮改回每小时、无在途、电脑空闲，因此本轮残留风险关闭。脚本本身未增强为通用可恢复初始化工具；不得无核查重跑，未来若复用应补故障恢复和待处理轮次清理 |
| P3，证据时序说明 | `evidence.json`的 `checks.device_after` 为busy，`tasks.*.configuration`保存的是创建时配置，不能代表最终状态 | `handoff-state.json`为之后实际GET核验结果：设备idle、Cron开启且每小时，其余计划关闭。最终报告应引用后者，不篡改早期证据 |

其他边界：

- `pg_restore --list`仅检查备份目录可读、包含预期表数据，**没有进行备份恢复演练**。
- 本次迁移摘要覆盖旧表的行内容，不覆盖序列、DDL、宿主文件、浏览器登录状态或全部部署配置。不能扩大为“所有配置逐字节一致”。服务重启后心跳、登录审计及新增演示记录发生变化是预期行为。
- 主线最终数据证明本机真实执行端参与了本轮合成脚本运行，较上一轮协议接收端测试扩大了验证范围；仍不代表Windows10远端电脑、锁屏、整机重启、浏览器业务自动化或生产服务器已验证。
- 当前本地机器人配置为0，没有向真实钉钉群发送；演示失败记录不能据此证明Markdown在真实群中的显示或送达。
- 不再使用旧1.1“无需迁移”流程回滚本次已迁移的本地库；如需恢复必须另按明确方案处理本次之后新增的数据。本审查不执行恢复或删除测试数据。
- 本地HTTP和非Secure Cookie只适用于loopback开发环境；不能把本机配置复制为公网生产部署。

## 质量状态

| 项目 | 状态 |
| --- | --- |
| Codex开发完成 | 本轮未改业务；本地启动与演示数据证据已复核 |
| 测试计划/用例已生成 | 主线LOCAL-01至LOCAL-06已审阅并与证据对应 |
| 自动化测试已执行 | 主线8轮实际任务、12项页面检查及令牌浏览器测试；本审查只读复核及文件摘要检查 |
| 人工验证已执行 | 未代替用户验收；浏览器自动化不算人工确认 |
| 剩余未验证 | 生产、备份实际恢复、真实群、真实业务网页、锁屏/整机重启和远端Windows10 |
| 独立复核通过 | 有条件通过，无未关闭P0/P1；一次性seed使用边界已披露 |
| CI通过 | 本轮未执行/未验证 |
| 开发最终确认 | 由主线及用户完成，未冒充人工确认 |
| 人工代码评审通过 | 未执行/未验证 |
| 允许发布 | 本轮只交付本地试用，不构成生产发布审批 |

Codex自检通过不等于开发自测确认、人工代码评审、CI验证或发布审批通过。
