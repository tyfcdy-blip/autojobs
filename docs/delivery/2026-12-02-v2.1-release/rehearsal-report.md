# 2.1 真实升级及恢复演练

日期2026-12-02，执行与生产隔离。本子任务仅新增`tests/integration/verify_v21_upgrade.py`和本记录/证据，没有修改已有验收程序、业务代码或升级器，没有操作生产、Git写入或真实钉钉群。

## 结果

最终候选`AutoJobs-Upgrade-2.1.0-20261202-r2`三组场景分别退出0，`passed=true`、`cleanup=true`，无清理失败。完整记录见[summary.json](rehearsal/summary.json)，共164份场景JSON；额外summary和static-checks不计入场景文件数。

|场景|实际验证|结果|
|---|---|---|
|normal-r2|真实旧安装→1.1 r5→2.0 r2→2.0.1 r1，创建成员及个人/平台MCP令牌、归属任务，再从0004迁移0005|通过；所有旧列/序列/设置投影一致，新API表空、Run新增列及审计详情初态正确|
|failure-r2|真实0005迁移提交后，命中候选`--validate`命令故障；两应用服务冻结，recover仍拒绝旧版接管；同包resume|通过；原备份/冻结证据保留，最终complete|
|target-change-r2|命名迁移子进程启动边界，临时将本夹具连接指向独占空库，真实子进程输出MIGRATION_SETTINGS_CHANGED|通过；源仍0004，错误目标public表/序列数0，环境原字节恢复，冻结后resume至0005|

三组均在升级前保存并在升级后实际核对：原账号密码摘要及原会话、设备令牌身份、成员角色、个人任务归属、MCP令牌、任务参数/环境/定时、所有原配置文件、原库ACL、历史升级日志与备份。密码摘要由旧users表完整投影证明未变，2.1阶段复用原会话通过真实API，不另声称在该阶段执行了密码重新登录。升级前重新添加禁用的加签合成机器人（离线等待420秒），其密文通过完整旧表投影及解密校验，网页原字段也精确保持。共享Nginx/PostgreSQL容器ID和StartedAt不变；其他项目原路由及数据库哨兵保持。

通过实际HTTPS，旧个人MCP令牌能读原任务，旧平台MCP令牌触发后`source=mcp`；新API令牌可触发`source=api`，同一请求编号重试返回同一run_id，未完成结果202；编辑空白名单后仍可查原结果且新触发403；取消后查询终态200。未执行该夹具脚本业务，终态结果为cancelled/null；真正脚本子进程写文件并返回ScriptOutcome的链路由2.1开发回归`test_open_api_http.py`覆盖，不能将本部署演练说成额外执行了业务脚本。

本新升级程序实际调用MCP具体工具；2.1的tools/list精确26断言来自开发回归，父程序的tools/list发生在旧2.0阶段，不冒称本演练新增了最终2.1工具计数证明。

## 环境、数据及恢复边界

真实Linux容器宿主Python3.6.15、Compose2.29.1、PostgreSQL17.11、Nginx1.31.1；并非实际生产CentOS7/Compose2.27.1机器。每场景独占runner/数据库/代理/网络/卷/随机端口；数据为UUID合成资料，无本机试用库或生产资料。任务包历史6份合计37,751,520字节，应用每服务192MiB资源限制。这是限定规模功能验证，不代表生产容量承诺。

每场景实际pg_dump备份恢复到本夹具额外数据库后，原表及序列摘要一致。恢复使用`--no-owner --no-acl`；原库ACL未变、备份TOC包含ACL/所有者/数据库注释材料另有检查，跨主机完整角色和授权恢复尚未验证。原业务库未执行restore覆盖。

命令故障及目标连接变化由夹具专属Docker包装程序注入，不修改候选升级包。诊断只写异常类型/函数位置和结构差异路径，不写locals或秘密原文。签名机器人禁用，程序没有发送真实钉钉消息。所有夹具资源均按标签和归属检查后清理；最后`docker ps`只剩原本机`autojobs-m1a-local-postgres-1`。

## 可追溯执行

使用backend锁定Python环境运行下列命令结构，各场景的精确arguments、所有阶段退出码在对应`invocation.json`和`upgrade-*-command.json`中：

```powershell
$env:PYTHONUTF8='1'
uv run --project apps/backend --frozen python tests/integration/verify_v21_upgrade.py --old-bundle-dir data/tmp/AutoJobs-Server-20261123-Container-Test --v11-bundle-dir data/tmp/v11-delivery/AutoJobs-Upgrade-1.1.0-20261128-r5 --v2-bundle-dir data/tmp/v2-delivery/AutoJobs-Upgrade-2.0.0-20261201-r2 --v201-bundle-dir data/tmp/v2-delivery/AutoJobs-Upgrade-2.0.1-20261201-r1 --bundle-dir data/tmp/v21-release/AutoJobs-Upgrade-2.1.0-20261202-r2 --evidence-dir data/tmp/v21-release-normal-r2
```

故障场景改为各自evidence目录，并分别增加`--migration-failure`或`--target-change`，三者并行独占运行。

最终harness SHA256：`8290bc725eabfd91cfdbd2b7a1dcf0f15d22dec9a704185305b0236616ed51e0`，三份invocation均与当前源码实算相同，绑定r2候选manifest。Ruff、format --check、py_compile和限定Git差异检查均实际退出0，完整命令及输出见[static-checks.json](rehearsal/static-checks.json)。

早期r1与r2仅候选probe格式字节变化，r1三场景也通过，但其忽略目录证据不参与本次最终发布判断。最终三场景全部针对r2重跑，未用r1替代r2证据。

本地演练通过待主线跨作者复核；生产升级、人工验收、真实业务系统/执行端监督、真实通知、CI和发布审批均未由本子任务执行。Codex自检不等于人工评审、CI或发布审批通过。
