# 共享站点批准更新：真实隔离演练

2026-12-03，执行模式为修复与复验，L3专项。未访问生产服务器、本机验收数据库或真实钉钉。环境为Windows Docker29.6.1下UUID独占Linux夹具：Python3.6.15、Compose2.29.1、Nginx1.31.1、PostgreSQL17.11；全部账号、设备、配置及凭据由夹具生成。真实HTTPS校验夹具CA，不绕过TLS。

## 实际执行与结果

在仓库根目录执行：

```powershell
$env:PYTHONUTF8='1'
uv run --project apps/backend --frozen python tests/integration/verify_shared_site_upgrade.py --old-bundle-dir data/tmp/AutoJobs-Server-20261123-Container-Test --v11-bundle-dir data/tmp/v11-delivery/AutoJobs-Upgrade-1.1.0-20261128-r5 --v2-bundle-dir data/tmp/v2-delivery/AutoJobs-Upgrade-2.0.0-20261201-r2 --v201-bundle-dir data/tmp/v2-delivery/AutoJobs-Upgrade-2.0.1-20261201-r1 --v21-bundle-dir data/tmp/v21-release/AutoJobs-Upgrade-2.1.0-20261202-r2 --candidate-bundle-dir data/tmp/v211-site-release/AutoJobs-Upgrade-2.1.1-20261203-r3 --evidence-dir data/tmp/v211-site-rehearsal-r1
```

完整进程退出0，`passed=true`、`cleanup=true`、`cleanup_failures=[]`，11项`shared_site_*`断言全部为true。本轮没有候选相关的非预期失败；故障注入的非零退出是预期验收步骤，不冒充成功命令。

候选manifest SHA256：`ddd8b12ce1cfbd868ac7488f599a89a4480f4b8ab85ed69d45c20d938f0f4643`。独立读取最终r3工件得到相同摘要，harness及全部基线manifest摘要见`rehearsal-invocation.json`。

| 场景 | 前置、操作和实际证据 | 结果 |
| --- | --- | --- |
| 建立真实旧现场 | 从原初装依次更新1.1、2.0、2.0.1、2.1.0；保留6个合计37,751,520字节历史任务包、内存约束和扩展配置 | 通过，复用旧全链断言 |
| 共享site漂移 | 新增独立A/B include并重排AutoJobs include，真实reload使A/B路由200；随后新增pending C include但不reload，C仍404 | 成功构造非location include差异与未发布配置 |
| 无显式批准/错误摘要 | 新r3不带flag、带全零SHA分别check；原journal、运行配置及Nginx worker保持 | 均按预期拒绝，无生产式绕过 |
| 其它配置保护 | 精确site SHA下临时为.env追加固定注释；check拒绝，journal和服务不动；finally精确恢复字节 | 通过，不因批准site放宽.env检查 |
| 已批准预检 | 使用当前精确site SHA执行check | 退出0，未重写旧journal |
| 开放前故障与恢复 | 仅在独占runner以一次性Docker包装器使候选compose create退出87；apply退出1并恢复原程序 | 旧镜像/完整环境/资源限制、会话、site及worker PID均保留，pending路由仍404 |
| 从recovered继续 | 同一r3包不带flag重新check/apply | 真实complete，0005同schema无DDL迁移 |
| 历史不可变 | 完成记录previous.json等于recovered记录，recovered.previous_journal原始字节SHA等于最初2.1.0 journal；此前历史文件逐项SHA一致 | 通过，历史原件未改写 |
| 当前共享配置保留 | site及所有conf/include文件逐字节摘要保持 | 通过 |
| 无Nginx重载 | 对比真实`/proc`中worker PID集合；成功、故障恢复及幂等路径均不变，pending C路由始终未发布，原A/B及其他项目保持 | 通过，未顺带激活他人磁盘改动 |
| 业务身份与配置 | 原账号/会话、任务/参数/定时、通知/MCP/API令牌API返回逐项相同；旧设备token识别同设备；旧MCP调用成功；旧API token触发并取消合成运行 | 通过，未发送真实通知或运行真实脚本 |
| 重复与后续检查 | 再次apply，随后无flag status、无flag check | 分别退出0，journal及worker PID保持 |
| 备份恢复 | 真实pg_dump/pg_restore到UUID独占库，比对冻结快照表/序列，ACL/数据库/注释元数据核验 | 通过，见rehearsal-backup-metadata.json |
| 清理与其它服务 | 共享Nginx/PostgreSQL容器ID、启动时间保持；独占容器/网络/卷/runner镜像清理，并再次按UUID标签查无遗留 | 通过 |

## 证据与边界

公开摘要为`rehearsal-summary.json`、`rehearsal-invocation.json`、`rehearsal-backup-metadata.json`、`rehearsal-fault-recovery.json`。私有全量夹具现场留在忽略目录`data/tmp/v211-site-rehearsal-r1`，其中可能含合成配置/凭据恢复材料，不提交Git或发送聊天。

本轮没有隔离重跑历史r2 CLI；隔离场景验证的是新r3默认仍严格拒绝漂移，原r2拒绝的服务器实际回执由主线另行记录。跨进程TOCTOU、未知配置图漂移、回执污染等专项由主线单元/独立复核覆盖，本演练不冒称已逐一实际故障注入。

harness的默认Ruff、编译、差异检查退出0；配置注入脚本在临时目录真实执行验证过生成文本；worker PID检查在自有Nginx容器实测并清理。首个PID检查的一行Python命令因shell引号出现SyntaxError(未创建容器)，改用heredoc后实测通过；不是产品或候选包缺陷。

**未验证：真实服务器更新、真实业务/Windows执行端效果及钉钉送达、生产Compose版本差异、CI、人审及用户验收。** AI演练与复核不等于人工评审、开发最终确认或生产发布审批；最终包、Git及现场状态由主线核对。
