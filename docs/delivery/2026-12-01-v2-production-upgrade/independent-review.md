# 2.0升级链路独立复核

日期：2026-12-01。规则版本1.0.0；模式：独立审查；等级：L3。基准为`codex/v2.0`、HEAD `b75e99f44a8f02a2766ffa507a741e2ca8bb1aa2`叠加本轮未提交修改。

本审查覆盖`upgrade_server.py`、`upgrade_support.py`、`upgrade_probe.py`、`build_server_bundle.py`、对应单元/文件边界测试及本轮计划。复验增加`apps/backend/src/autojobs/migrations/env.py`和迁移连接测试。审查者未实施这些文件；自己实现的`upgrade_nginx.py`及其测试排除在独立结论之外，由主线及其他代理复核。未连接生产、数据库或读取真实秘密文件。

## 当前结论

**本地r2升级包技术门禁通过。** P1-01及P2-01均已修复并完成复验关闭；独立代码审查、单元回归、真实PostgreSQL连接/事务用例、三场景独占Docker演练及包一致性证据齐全，未发现未关闭P0/P1。本结论限本地交付包与已记录环境；生产实际机器、人工验收、CI及发布审批未验证，不能据此宣称生产已升级或已获发布批准。

首轮候选为`data/tmp/v2-delivery/AutoJobs-Upgrade-2.0.0-20261201-rc1`，仅用于隔离演练。实读manifest的SHA256为`bc414c42767fac76ff6f17473ff3685cd4ca6db4a55c2e3ff5296d9885ca1603`。核对了其中`upgrade_server.py`、`upgrade_support.py`、`upgrade_probe.py`、`upgrade_nginx.py`、`upgrade.sh`的清单摘要与当前源码字节一致；这项核验不表示接受代理实现的独立审查。

## 缺陷与复验

| 编号 | 等级/状态 | 条件、证据及影响 | 修复验收 |
| --- | --- | --- | --- |
| P1-01 | P1，已关闭 | 首轮`upgrade_server.py`在候选只读probe前核对部署文件，但probe结束后直接调用migrate；`upgrade_support.image_python`会再次解析Compose，迁移脚本再读取Settings且仅核对迁移head。若两次读取之间`.env.shared`被修改为另一数据库连接，迁移可先写入另一个数据库，之后才因受保护文件/数据摘要不一致停止。迁移子进程缺少与冻结证据绑定的写前身份及有效设置检查。 | 已新增`guarded_migrate`：只构造一次Settings，先核对冻结settings/environment摘要，再在`engine.begin()`的同一connection内核验数据库、用户、安装注释及版本，并将此connection交给Alembic。env.py外部连接分支不另开连接；异常由外层事务回滚并关闭连接。apply/resume均传原冻结证据。11项边界用例及真实PG事务用例通过；实际Docker错误目标注入命中MIGRATION_SETTINGS_CHANGED，源库仍0002、错误目标库表/序列数0，冻结后resume成功且原备份不变。 |
| P2-01 | P2，已关闭 | 首轮`resume_migration`未像旧resume一样在stop/create之前检查现场现有容器归属与runtime；create后仅比较新容器与原冻结runtime。中断期间人工修改资源或替换容器，可能被先行重建覆盖。 | 已新增`verify_resume_runtime`并在任何stop/create前调用。允许原版、候选版及一次create中断时两者混合；逐服务核验不可变镜像、Compose归属、环境与完整运行设置。资源、环境、项目、镜像、启动命令漂移均有拒绝用例，联合183项回归通过。 |

## 已执行证据

环境：当前Windows工作区，`apps/backend/.venv/Scripts/python.exe`。测试使用合成资料和临时文件；Docker/HTTP及数据库边界在这些单测中被替换，不代表真实外部系统通过。

```text
$env:PYTHONUTF8='1'; $env:PYTHONDONTWRITEBYTECODE='1'; & apps/backend/.venv/Scripts/python.exe -m pytest tests/integration/test_upgrade_server.py tests/integration/test_upgrade_probe.py tests/integration/test_server_bundle.py -q -p no:cacheprovider --tb=short
```

实际结果：退出码0；164通过、0失败、0跳过，3.06秒。覆盖原配置/镜像身份与运行资源检查、数据库摘要、迁移阶段身份、迁移后禁止旧程序恢复、合法中断版本继续、开放后新写保留、迁移容器归属及清理、投影保留未知列、初始角色/归属/令牌状态、交付清单/归档边界。

另使用Python标准库实读候选上述五文件并比较SHA256/源码字节；宿主执行的`upgrade_server.py`、`upgrade_support.py`、`upgrade_nginx.py`按Python3.6语法解析成功，退出码0。`upgrade_probe.py`在Python3.12应用镜像内运行，不误记为宿主3.6脚本。

修复后独立复验：

```text
$env:PYTHONUTF8='1'; $env:PYTHONDONTWRITEBYTECODE='1'; & apps/backend/.venv/Scripts/python.exe -m pytest tests/integration/test_upgrade_server.py tests/integration/test_upgrade_probe.py tests/integration/test_upgrade_migration.py tests/integration/test_server_bundle.py -q -p no:cacheprovider --tb=short
```

实际结果：退出码0；183通过、0失败、0跳过，2.93秒。迁移函数真实执行，DB连接/事务和Alembic写入边界用合成对象隔离；核对同一Settings/connection传递、设置漂移在连接前拒绝、身份错误在写前拒绝、失败回滚、连接释放及异常脱敏。未把这些对象当作真实PostgreSQL事务证据。rc1包含首轮代码，不用于交付；修复后r2已重新构建并完成下述校验和演练。

修复后`AutoJobs-Upgrade-2.0.0-20261201-r2`已完成独立包检查，均退出码0：调用`install_container.verify_payload`验证全部22份负载；逐字比较5份升级入口/模块与当前源码；检查宿主模块Python3.6语法、shell及校验文件LF；流式读取归档全部23文件（含manifest）逐个核对大小/SHA256，核对清单完整、无重复或链接、mtime与manifest创建时间一致。没有解压或执行镜像。

| 项目 | 独立实读结果 |
| --- | --- |
| r2压缩包大小 | 63,596,866字节 |
| r2压缩包SHA256 | `38137e8cca8d1824c46ff0d0f0ab23536522b29c7f69582c6d4776c20685ff93` |
| r2 manifest SHA256 | `a0fda4979a80e70ed659845a2e91a22d5c07bfe79f8724a63cdc03b13c37b0d8` |
| 清单镜像标签 | `autojobs-server:2.0.0-20261201-r2` |
| 清单镜像ID | `sha256:0f9656e7e7052f530cdef1316be0532ab958a05f9508a7258112eb69299a6f63` |
| 清单平台 | `linux/amd64`；实际镜像运行由隔离演练验证 |

主线新增证据已由本审查者实读核对：`backend-tests.xml`为247项、失败/错误/跳过均0，JUnit时间164.565秒；其中`test_migration_uses_supplied_connection_and_external_transaction`、`test_failed_upgrade_rolls_back_all_revisions_on_supplied_connection`均通过，补足真实PostgreSQL同连接、外部事务提交/回滚及跨迁移失败回滚证据。`upgrade-tests.xml`为255项、失败/错误/跳过均0，JUnit时间4.724秒。上述测试由主线执行，本审查者核对证据，不重复宣称自行执行数据库测试。

`container-build.json`记录的r2镜像ID与交付清单一致、51份源码比对无差异、退出码0；本审查者又独立将这51个摘要逐项与当前backend/MCP源码比较，全部一致。`artifacts.json`的包大小、包摘要和manifest摘要与本审查实算结果一致。

## 真实隔离演练复核

三场景由独立演练代理执行，本审查者实读其专属证据并核对测试代码断言。三份invocation均绑定上述r2 manifest；harness SHA256为`980be0351cf8aebd2867d8d319344754eb026b1810de6354971c9bdeaefc3f67`，与当前`tests/integration/verify_v2_upgrade.py`实算一致。文档目录内所引用的结果、invocation、迁移与MCP证据已逐字与原始临时目录副本比较一致。完整执行参数、退出码和各场景证据入口见[演练汇总](rehearsal/summary.json)。

环境为独占Docker资源，Python3.6.15引导、Compose2.29.1、Nginx1.31.1、PostgreSQL17.11；三场景均退出码0、passed=true、cleanup=true且cleanup_failures为空。

| 场景 | 独立核对的验收证据 |
| --- | --- |
| normal | 真实旧安装→1.1 complete→2.0一次apply完成；活动轮次阻断且不覆盖旧journal；13张旧表投影、ACL、配置、账号密码/会话/设备身份和任务字段保留；专库备份已在独占库恢复；新增令牌后重复apply幂等；其他项目路由/数据库保留且共享PG/Nginx未重启。见[正常结果](rehearsal/normal-r2/results.json)、[迁移保留](rehearsal/normal-r2/migration-preservation.json)。 |
| failure | 真实迁移已到0004后命中故障点，API/control停止；recover仍保持migration_blocked，禁止旧版接管；同一operation/frozen备份下resume完成。见[故障恢复](rehearsal/failure-r2/migration-failure-resume.json)。 |
| target-change | 在真实迁移子进程启动边界注入另一数据库连接。拒绝进程退出码1、context_guard_refused=true；源库仍0002，错误目标库public表和序列数0；环境原文恢复、服务冻结、原备份保留，随后resume至complete。见[错库拒绝](rehearsal/target-change-r2/migration-target-change.json)。故障注入只在隔离Docker命令边界，产品迁移检查与数据库均真实执行。 |

MCP证据确认TLS验证、匿名401、认证200、25项工具及真实list_tasks成功。演练使用6份历史任务包合计37,751,520字节、201,326,592字节服务内存限制；这些是本次样本与环境，不外推生产容量或长期性能结论。

## 已核对的设计边界

- 原安装目录保持身份来源；既有1.1完成记录经status检查后，使用其candidate override作为当前原版本，而非回到初次安装镜像。旧journal另存到本轮事务目录。
- `migration_started`在执行迁移之前持久化；此后recover拒绝旧程序接管，错误路径保留恢复材料。开放标记在启动API前写入，避免断电后误把潜在新写当作可自动回退。
- 未开放前，目标版本需同时满足旧数据投影、设置、序列及新增字段初始态；已开放后resume允许合法新写，只完成同一候选版本，不覆盖数据库。
- 投影仅删除明确新增的字段和令牌表，保留未知旧列、列顺序和主键排序；原完整快照仍存在。任务归属初始态SQL与0004迁移的唯一创建审计规则一致。
- 固定Docker本机socket；临时迁移容器使用不可变镜像ID、事务标签和精确名称，清理前检查归属。原始进程失败输出不直接进入交付日志；恢复记录可能含敏感数据，维持私密目录/文件权限。
- 打包登记新代理helper，使用已有白名单复制公开部署文件；前端敏感文件/私钥标记检查、清单摘要、原子独占交付沿用现有实现。

## 未验证与质量状态

实际生产机器与其共享Nginx配置、真实CentOS7操作系统、人工浏览器验收、真实钉钉群送达、长期负载及CI未验证。Python3.6.15容器引导通过不等于生产CentOS7已通过；隔离服务数据与包一致性不等于生产数据已经迁移。已修改过原共享站点的现场会保守阻断，不能据本地通过自动覆盖其他管理员新增的配置。

质量状态：Codex开发完成和计划/用例已形成；自动化执行及本地包技术门禁通过；本审查范围的独立复核通过，P1/P2均关闭；人工验证、开发人员最终确认、人工代码评审、CI及生产发布审批均未取得。代理helper独立复核由主线/其他代理负责，不混入本审查者对自身实现的结论。**允许作为本地验收通过的升级包交付并进入现场预检；是否现场发布仍以生产预检、操作者确认及真实执行回执为准。**

Codex自检通过不等于开发自测确认、人工代码评审、CI验证或发布审批通过。
