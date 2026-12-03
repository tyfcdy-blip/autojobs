# 2.1.1 r2 保留配置升级：真实隔离演练

2026-12-03，Windows宿主Docker29.6.1，独占Linux夹具中Python3.6.15、Compose2.29.1、Nginx1.31.1、PostgreSQL17.11。未连接本机验收库、生产服务器或真实钉钉；全部账号、设备、参数及密钥为夹具生成。调用通过可信夹具CA的真实HTTPS，不关闭证书校验。

## 最终结果

最终r4完整命令退出0，`passed=true`、`cleanup=true`、`cleanup_failures=[]`。实际依次初装→1.1r5→2.0r2→2.0.1r1→2.1.0r2→2.1.1r2。候选同schema来源`0005_external_api`，不执行DDL迁移，既有运行数据逐表摘要、序列、有效环境/设置由真实升级器冻结核对，未放宽断言。保留超过37MB的6个历史任务包以及原运行容器内存限制和扩展配置。

```powershell
$env:PYTHONUTF8='1'
uv run --project apps/backend --frozen python tests/integration/verify_v211_upgrade.py --old-bundle-dir data/tmp/AutoJobs-Server-20261123-Container-Test --v11-bundle-dir data/tmp/v11-delivery/AutoJobs-Upgrade-1.1.0-20261128-r5 --v2-bundle-dir data/tmp/v2-delivery/AutoJobs-Upgrade-2.0.0-20261201-r2 --v201-bundle-dir data/tmp/v2-delivery/AutoJobs-Upgrade-2.0.1-20261201-r1 --v21-bundle-dir data/tmp/v21-release/AutoJobs-Upgrade-2.1.0-20261202-r2 --candidate-bundle-dir data/tmp/v211-release/AutoJobs-Upgrade-2.1.1-20261203-r2 --evidence-dir data/tmp/v211-release-rehearsal-r4
```

候选manifest及各基线manifest的SHA见`rehearsal-invocation.json`；harness本次摘要亦在其中。结果布尔证据见`rehearsal-summary.json`。

| 核对范围 | 实际结果 |
| --- | --- |
| 同schema与原配置 | complete；原会话、账号、任务完整配置、参数、定时/下一计划、渠道及MCP/API令牌API返回逐项相同；冻结逐表/序列/设置摘要由升级器核对一致 |
| 设备与凭据 | 原设备令牌获取同一设备身份；升级前MCP令牌调用工具成功；升级前API令牌查询原取消运行并触发新运行成功，随后取消测试轮次 |
| 前端资料 | 13个内部登记资料(含系统校验工件)经真实HTTPS获取，长度和SHA与catalog一致；3个PNG及/autojobs/前缀校验成功 |
| 幂等 | 新数据写入后再次apply及status成功，journal保持同一complete记录 |
| 备份恢复 | 真实pg_dump/pg_restore至UUID独占隔离库，原表/序列摘要与冻结快照逐项比较一致；ACL与数据库元数据保留，见rehearsal-backup-metadata.json |
| 共享服务 | PostgreSQL及Nginx容器ID和启动时间保持；既有其他项目页面/API及数据库保护检查通过 |
| 清理 | 独占容器/网络/卷/runner镜像清理完成，cleanup=true，无失败 |

## 失败与复验轨迹

不隐藏失败，也不把失败称为成功用例：

1. r1夹具调用错误：旧原始Installer-v2缺少后来补充的install-container.sh，初装预检exit127，未进入候选升级；cleanup=true。使用历史已验证的Container-Test引导包修正前置条件。
2. r2使用候选2.1.1r1：原链至2.1.0通过，候选apply退出1并安全恢复原2.1.0；cleanup=true。
3. r3再次使用同一候选r1并启用既有脱敏诊断：确认`ensure_runtime_preserved`严格拒绝新增镜像label，唯一差异`.labels.org.opencontainers.image.version`；phase=recovered，has_frozen=true，cleanup=true。见`rehearsal-rejected-r1-diagnostic.json`。升级器未降低配置保护，未修改候选r1包。
4. 主线移除构建时额外添加的label并独立生成r2候选。r4在全新独占夹具复验上方完整链，退出0及清理通过，关闭该构建缺陷。

私有全量运行现场和逐步命令回执保留于`data/tmp/v211-release-rehearsal-r1`至`r4`，不提交其中可能涉及配置或凭据恢复材料的现场。以上公开摘要只含固定命令、manifest/harness摘要、异常类型/代码位置及布尔结果，不包含令牌原文、账号密码或通知秘密。

## 验证边界

本演练没有操作实际生产服务器，不等于生产已升级。没有运行真实业务脚本、真实Windows执行电脑或向钉钉群发送消息；原身份HTTP核验不等于Windows整机网络/重启验收。人工评审、用户验收及CI未由本演练执行。Codex自检与独立复核不等于人工确认或发布审批。
