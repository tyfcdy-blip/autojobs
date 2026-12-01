# 代理升级及演练证据独立复核

日期：2026-12-01。模式：独立审查，沿用本次L3升级等级。审查人是未实现代理模块及V2演练夹具的另一AI子代理；本报告不作为人工评审。本子代理此前实现了升级flow，因此这里**不把对flow、迁移进程或探针实现的阅读算作独立复核**。

## 审查范围与结论

只读审查 `config/deploy/upgrade_nginx.py`、`tests/integration/test_upgrade_nginx.py`、`tests/integration/verify_v2_upgrade.py`，并追溯后者复用的安装、备份恢复及故障注入辅助函数。未修改上述代码，未读取生产秘密，未连接生产、网络或数据库。新增本报告及独立测试XML。

基准提交 `b75e99f44a8f02a2766ffa507a741e2ca8bb1aa2`，本次工作区包含未提交实现。审查范围内未发现未关闭P0/P1或必须修改的P2；代理实现及已完成r2演练证据的复核通过，保留下述验证边界。

| 文件 | 审查时SHA256 |
| --- | --- |
| upgrade_nginx.py | 240a23698c69a9e87385ce2ccc259ac285e3e32f1d6ef6da5eb5f64c591c6637 |
| test_upgrade_nginx.py | e1c0e4dfa2c685558295e54efd36256c4c600e10718ba7bbfb5be23c3f7e005d |
| verify_v2_upgrade.py | 980be0351cf8aebd2867d8d319344754eb026b1810de6354971c9bdeaefc3f67 |

## 实现与测试核验

- 代理预检核对安装身份、原片段路径及摘要、共享站点摘要；只有与登记模板精确相符的旧片段或相同新版片段可以处理。未知location、冲突MCP入口、共享站点或片段外部修改会拒绝，不能借升级覆盖其他项目。依据 `upgrade_nginx.py:30`。
- 新增精确MCP location，原片段其他字节、LF/CRLF形式及共享站点保留。写入前备份本轮原片段，备份、候选和原共享站点均有摘要门禁；不会使用初次安装前的站点备份撤销整个AutoJobs入口。依据 `upgrade_nginx.py:72`、`:96`。
- 切换严格执行 `nginx -t` 后再reload；失败时恢复本轮旧字节并重新检查、reload。回退失败单独报告“未确认”；现场片段、备份、候选或共享站点被外部修改时拒绝写入，不把写回旧文件当作运行态已经恢复。依据 `upgrade_nginx.py:128`、`:141`、`:154`。
- 完成校验要求候选片段摘要，不能用升级前片段冒充完成。单测覆盖旧模板冻结摘要、成功/幂等、两种换行、未知与冲突配置、配置检测及reload失败、回退失败、四类文件漂移和路径/模板拒绝。Docker命令边界使用Mock；真实文件读写、摘要、原子替换及异常路径没有被Mock掉。

独立实际执行：

```text
apps/backend/.venv/Scripts/python.exe -m pytest tests/integration/test_upgrade_nginx.py tests/integration/test_install_nginx.py -q -p no:cacheprovider --junitxml=docs/delivery/2026-12-01-v2-production-upgrade/proxy-review-tests.xml
```

退出码0，72通过、0失败、0跳过；证据见 `proxy-review-tests.xml`。此前一次命令误写不存在的 `test_nginx_merge.py`，pytest未执行用例；随后检索确认实际文件 `test_install_nginx.py` 后按上面命令重新执行，不把首次路径错误算作通过。

## r2真实演练证据复核

三场景由主线/演练代理实际执行，本代理未独立重跑Docker演练；本代理实际读取了下列目录的 `results.json`、故障专项回执、正常场景MCP和迁移保留回执，以及三份 `invocation.json`：

- `data/tmp/v2-production-rehearsal-normal-r2/`：`passed=true`、`cleanup=true`、`cleanup_failures=[]`；正常apply直接complete，不依赖resume。
- `data/tmp/v2-production-rehearsal-failure-r2/`：实际消费故障标记，源库已经0004，两服务停止，recover仍保持冻结；同operation_id及原frozen证据保留，resume完成。
- `data/tmp/v2-production-rehearsal-target-change-r2/`：命名迁移容器启动边界真实改变本夹具连接；迁移进程返回固定上下文拒绝码，退出1；环境原字节恢复，源库仍0002，错误目标库public表与序列数为0，两服务冻结；同事务resume完成。

三个场景的调用记录清单摘要均为 `a0fda4979a80e70ed659845a2e91a22d5c07bfe79f8724a63cdc03b13c37b0d8`，与 `artifacts.json` 登记的r2一致；调用记录的harness摘要与上表当前文件一致。包内代理文件实际摘要、清单登记摘要和上表源码摘要一致。

夹具证据具备以下可核验约束：先真实建立1.1 complete再升级；活动轮次拒绝时上一journal不变；原历史文件与完整父journal保留；使用原账号密码/会话和设备令牌真实访问；HTTPS MCP匿名401、认证200并成功调用只读工具；其他项目两条路由及独立数据库sentinel不变；共享Nginx/PostgreSQL容器ID和StartedAt不变。夹具最终清理以随机专属项目及资源所有权标签为边界。

备份恢复确实进入独立新库并比较全部旧表和序列摘要；原库不执行restore。代码对TOC保留ACL及数据库元数据另作检查，对原库ACL另作前后比较，没有以一次目录列表代替恢复执行。

## 验证边界与质量状态

- 真实r2证据来自Python3.6.15、Compose2.29.1、Nginx1.31.1、PostgreSQL17.11隔离环境，不能冒充生产CentOS7或现场配置验证。
- `nginx -t`/reload失败后的回退路径本轮是文件级单测及模拟进程失败；三场景实际Nginx均走成功切换，未声称真实Nginx故障回退已经演练。
- 备份恢复使用 `--no-owner --no-acl`；证明数据/序列恢复，原ACL保持与备份ACL元数据另有证据，不证明跨库所有者/ACL完整重建。
- 真实业务、真实钉钉群送达、全部生产共享项目和人工验收仍未验证。已验证的“其他项目”只指隔离夹具中的路由和sentinel。

范围内代码独立复核：通过。独立自动化执行：72项通过。三场景真实结果：已完成且证据复核通过，非本代理重跑。人工代码评审、CI、开发最终确认、生产现场预检及发布：本报告均不作通过判定。

AI自检结论：有条件通过，条件为保留本节边界并完成主线发布门禁。**Codex自检通过不等于开发自测确认、人工代码评审、CI验证或发布审批通过。**
