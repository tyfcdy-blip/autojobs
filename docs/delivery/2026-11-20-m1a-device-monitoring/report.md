# M1A 中台接入与设备监控交付

日期：2026-11-20，Asia/Shanghai。模式：全过程开发。等级：L3，涉及认证、设备凭据、数据库事务、Windows 并发及 Python/Vue 联动。基准 `179627cfeeae6d3e405dcf7a22f06689ecebad36`，工作分支 `feat/m1-device-monitoring`。开工工作区干净；本轮修改尚未 commit/push，没有部署云服务器或实际执行电脑。

## 任务闭环

用户确认第一版两人均为管理员。本轮完成 M1A：独立管理员登录/退出、一次性配对码、设备登记与撤销、真实心跳、设备总览/分页/详情、本机连接状态，以及断线与重启边界。账号由 CLI 交互创建，无默认密码。

本轮不包括 M1B 上传分发/远程启动停止/云端结果账本，也不包括后续集中定时、环境自动安装与钉钉。现有 M0 本机任务继续可用；心跳只证明连接和占用，不证明业务成功。Win10 现场未验收，不把本轮本地开发当无人值守上线。

| 需求 / 工作包 | 实现位置 | 用例与实际结果 | 状态 |
| --- | --- | --- | --- |
| WP01 协议、环境 | `packages/protocol/`、`config/deploy/`、M1A接口契约 | 严格类型/长度/序号/UTC/非法UTF-8共28项；本地PG17.12容器健康 | 完成 |
| A01–03 / WP02 两个独立管理员 | `apps/backend/src/autojobs/services/auth.py`、API与CLI | 两身份、Argon2、会话轮换/撤销/过期、CSRF/Origin、限速、非法输入/秘密不回显；含于32项后端测试 | 完成 |
| D01–04 / WP02 设备与状态 | `services/devices.py`、PostgreSQL模型/迁移 | 一次性/过期/并发配对、撤销竞争、重复/逆序/冲突心跳、原ACK、失联保留活动、分页与总览；含于32项 | 完成 |
| N01–03 / WP03 本机联网 | `apps/agent/src/autojobs_agent/cloud/`、CLI/runtime/status | DPAPI、先持久序号、超时/撤销、机器锁失败不联网、网络阻塞仍控制本地超时、旧快照恢复；含于189项完整回归 | 完成 |
| RV04 / WP03 快照并发修复 | `windows/files.py`、contracts/runtime、cloud凭据/状态 | 有界快照锁、真实读写冲突回归；独立4线程及3进程各500次替换均0错误 | 完成 |
| U01 / WP04 中台页面 | `apps/frontend/src/` | 26项组件/API适配/取消竞态测试；桌面与窄屏视觉；输入/错误/空数据/配对/撤销/401 | 完成 |
| D04 / WP03 本机窗口 | `apps/agent/desktop-ui/` | 22项组件回归、构建及资源发布 | 完成 |
| E01 / WP01 真实浏览器闭环 | `apps/frontend/e2e/`、`tests/integration/m1a_fixture.py` | PostgreSQL+真实HTTP+Chrome+DPAPI+worker；最终1条完整场景通过，54.1秒（总58.8秒） | 完成 |
| F01 / WP02、WP01 恢复 | 后端迁移测试、`tests/integration/test_m1a_backup.py` | 初始迁移降级重升、约束故障回滚、应用重启；真实pg_dump/pg_restore额外1项通过 | 完成 |
| S01 / WP02 本地规模 | `apps/backend/tests/test_device_scale.py` | 10→1000台，总览2条SQL，20/100条分页固定3条SQL，数据库返回量受限 | 完成 |
| WP05 独立AI复核 | [审查记录](review.md) | 发现问题修复并独立复验；最终增量审查包括夹具清理与窄屏修复 | 完成，见审查边界 |

范围扩展仅用于关闭本轮发现的直接相关缺陷：Windows状态读写协调、E2E自有进程树清理和窄屏表格溢出；没有改数据库存量业务、任务状态协议、生产配置或核心依赖路线。原生成的本机窗口JS资源随构建替换，引用及资源摘要由现有发布脚本更新。

## 测试证据

环境：Windows11 build26100、CPython3.12.7、uv、Node24.18.0、pnpm11.9.0、PostgreSQL17.12（本机Docker）、Chrome157.0.8103.79。独立视觉还使用已安装Edge。测试数据库是新建开发容器；每项数据库测试使用随机schema并清理。所有账号、设备名和任务均为合成数据，不调用业务网页、数仓、真实机器人或生产环境。

实际命令如下；`cd`表示该行工作目录，未把命令串末尾的成功当作前面失败已通过。失败及修复单独记录于 [缺陷记录](defects.md)。

| 工作目录 / 命令 | 最终退出码与证据 |
| --- | --- |
| 根：`docker compose --env-file config/deploy/.env -f config/deploy/compose.dev.yml config --quiet`；`up -d`；`ps` | 均0；仅本机54329端口，新卷；running healthy |
| `packages/protocol`：`uv run --frozen pytest -q` | 0；28通过、0失败、0跳过 |
| 同目录：`uv run --frozen ruff check src tests`；`uv run --frozen mypy src`；`uv build` | 均0；mypy2文件；wheel/sdist生成 |
| `apps/backend`：设置下文测试URL环境后 `uv run --frozen pytest -q` | 0；主线最终32通过、0失败、0跳过，9.55秒；1项依赖弃用警告 |
| 同目录：`uv run --frozen ruff check src tests ../../tests/integration`；`uv run --frozen mypy src` | 均0；mypy19文件 |
| 同目录：`uv run ruff format --check src tests`；`uv build` | 均0；27文件格式检查；构建包包含迁移文件，详见后端验证记录 |
| 同目录：`uv run --frozen pytest ../../tests/integration/test_m1a_backup.py -q` | 0；1通过，2.21秒，真实逻辑备份/恢复 |
| 同目录：`uv run --frozen pytest ../../tests/integration/test_m1a_fixture_cleanup.py -q` | 0；3通过，0.82秒；模拟外部终止边界，验证清理失败仍处理后端及已退出竞争 |
| `apps/agent`：`uv run --frozen --extra desktop pytest -q` | 0；最终189通过、0失败、0跳过，44.21秒，包含M0完整回归 |
| 同目录：`uv run --frozen --extra desktop ruff check src tests`；`uv run --frozen --extra desktop mypy src`；`uv build` | 均0；mypy24文件；agent0.2.0 wheel/sdist |
| `apps/agent/desktop-ui`：`pnpm test`；`pnpm typecheck`；`pnpm build` | 均0；22通过、0失败、0跳过；3个离线资源发布 |
| `apps/frontend`：`pnpm typecheck`；`pnpm test`；`pnpm build`；`pnpm exec tsc --project tsconfig.e2e.json` | 均0；最终26通过、0失败、0跳过；生产构建与E2E类型检查完成 |
| 同目录：`$env:AUTOJOBS_E2E_BROWSER_CHANNEL='chrome'; pnpm test:e2e` | 0；最终1通过，54.1秒（总58.8秒）。此前修正夹具后完整通过1次约1.1分钟；没有将失败运行计入通过 |
| 根：`python scripts/check_project.py` | 0；38文件、13目录与元数据有效 |
| 根：`python -m unittest discover -s tests/unit -v` | 0；27项中24通过、3跳过，10.902秒；当前Windows无符号链接创建权限 |
| 根：`python -m compileall -q scripts tests`；`git diff --check` | 均0；模板编译与差异空白检查 |

数据库URL只在被忽略的文件和进程环境中保存。主线后端测试实际注入命令（工作目录 `apps/backend`）：

```powershell
$env:AUTOJOBS_TEST_DATABASE_URL=(Get-Content ../../data/tmp/m1a-database-config.json | ConvertFrom-Json).url
uv run --frozen pytest -q
```

浏览器完整场景：错误密码→正确登录→空列表→网页生成码→真实DPAPI配对→未启动显示离线/待确认→启动显示在线/空闲→真实本地任务显示忙碌→停止API时本机仍完成→恢复API且没有重跑→第二轮运行中强停自有worker进程树→失联保留活动→重启显示待核实→390px无页面横向溢出→撤销并收到设备401→退出与刷新仍需登录。API中断期间代理输出ECONNREFUSED是故障注入的预期证据，不是被忽略的失败。

真实备份恢复在独立schema进行，验证账号登录、设备ID/序号/活动/接收时间、原ACK和配对码已消费状态保留；不是生产备份制度或灾难恢复演练。规模样本不含公网开销：1000台总览7.411ms、20/100条首屏9.197/9.965ms，仅本机边界测量，不承诺生产吞吐。更完整记录见 [后端验证](../../../apps/backend/VERIFICATION.md)、[前端验证](../../../apps/frontend/verification/README.md)。

图像来自实际页面： [登录](screenshots/login.png)、[总览](screenshots/overview.png)、[电脑详情](screenshots/device-busy.png)、[窄屏](screenshots/device-mobile.png)。主线实际查看总览/详情/窄屏，内容无重叠、页面无横向溢出，表格局部允许横向滚动。主机名在留存截图遮罩，密码/配对码不截图。前端单独合成HTTP视觉记录与真实E2E明确区分。

## 问题、风险与回滚

发现的P1/P2/P3及复验见 [缺陷记录](defects.md) 与 [独立审查](review.md)。已审查并验证范围没有未关闭P0/P1。

- 真实E2E早期失败未计通过。Windows文件读写冲突有独立复现并已修复；测试中原先只终止venv launcher，不能充分表达“强停整个worker”的故障条件。夹具改为只终止自己持有Popen的整棵子树，并保留进程归属、每轮独立日志和安全失败摘要。去除临时堆栈注入后再次完整通过。不能把早期无完整诊断的所有失败声称为同一根因。
- 已知非阻断P2：Starlette对httpx测试客户端发出后续升级提示；本轮未为消警告升级核心依赖或引入第二客户端。前端运行依赖audit结果见其记录，不等于全仓库安全认证。
- Windows10双机、锁屏/重启/浏览器会话、真实TLS与云端反向代理、长时间运行、生产账号恢复与轮换、保留策略和灾难恢复未验证。Python后端依赖未做完整外部漏洞库扫描。
- 当前反向代理后同一代理地址共享登录限速；生产入口限流/超时/来源必须另行评审。设备令牌受当前Windows用户DPAPI保护，不可随意搬到其他账号/电脑。
- 不提供默认生产账号，未保存真实钉钉Webhook。`.env`和临时连接文件已确认被Git忽略。本轮无新增真实外部写操作。

回退本地版本前停止相应前后端/worker，保留运行账本、DPAPI凭据和数据库；M0账本格式未变，但回到M0将失去联网显示。不要删除未知占用或自动重跑。Alembic初始降级会删表，只在隔离schema验证；生产不可将其直接当回滚。实际部署与备份恢复方案仍需批准。启动入口见 [M1A本地手册](../../runbooks/m1a-local-development.md)。

本轮没有commit、push、merge或部署。独立测试进程/临时schema由夹具清理，最终查询无 `autojobs_%` 临时schema、8000/5173无测试服务监听；本轮开发数据库已执行Compose stop（退出0），保留本地卷，下次按手册up即可恢复。Git状态包含135个变更/新增/删除路径（含源码、锁文件、测试、文档和截图），未暂存；24份本轮Markdown文件的本地链接检查无失效链接。构建产物在被忽略的dist目录；旧M0现场包不自动升级为M1A发行包。

## 质量状态

| 状态项 | 结论 |
| --- | --- |
| Codex开发完成 | 是，仅M1A范围 |
| 测试计划/用例已生成 | 是，计划矩阵、代码用例及本报告可追踪 |
| 自动化测试已执行 | 是，关键用例、构建、恢复与真实闭环通过 |
| 人工验证已执行 | 否，AI浏览器检查不冒充人工验收 |
| 剩余未验证项 | Win10双机、生产TLS/长期运行/部署恢复等，见上文 |
| 独立复核通过 | 独立AI代码复核有条件通过，发现项已修复复验；不是人工评审 |
| CI通过 | 本轮未执行，之前main模板CI不适用于当前修改 |
| 开发最终确认 | 用户尚未作出最终验收确认 |
| 人工代码评审通过 | 未执行 |
| 允许发布 | 否；仅完成本机开发验证，生产门禁未通过 |

**AI自检结论：有条件通过。** 关键本地证据齐全，无已知未关闭P0/P1；存在已披露的非阻断警告与现场/生产未验证项。下一门禁为开发人员验收确认、人工专项评审、当前分支CI以及Win10现场验证；下一开发工作包为M1B脚本上传分发和远程运行闭环。

**Codex自检通过不等于开发自测确认、人工代码评审、CI验证或发布审批通过。**
