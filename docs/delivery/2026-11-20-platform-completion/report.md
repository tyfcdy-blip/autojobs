# 完整平台开发与 Windows 11 本地试点交付

日期：2026-11-20，Asia/Shanghai。模式：全过程开发。等级：L3，涉及设备授权、运行状态、数据库、并发和外部通知。基准 `179627cfeeae6d3e405dcf7a22f06689ecebad36`；分支 `feat/m1-device-monitoring`。继续保留此前M0/M1A未提交修改，本轮未commit/push、未部署云服务器。

## 一、任务闭环

用户授权直接完成剩余阶段，由Codex逐步测试，最终由用户验收；本轮试点改在当前Win11。已完成六个页面、任务运行/定时/环境/通知及本地试点，仍须用户核对真实业务和实际渠道。

| 需求—阶段 | 实现位置 | 用例 / 证据 | 状态 |
| --- | --- | --- | --- |
| C01/M1B 任务包与版本 | protocol/artifacts、backend tasks/TaskVersion、TaskDetail | ZIP安全/容量/CRC/入口；真实网页上传汇总包并成功返回数量10 | 完成 |
| C02/C03/M1B 远程运行 | dispatch/runs、agent ExecutionClient/RemoteExecution/Worker、RunDetail | 实际Windows Job执行；幂等、越权、结果/退出/清理证据、事件丢回执重传 | 完成 |
| C04/C05/M2 队列和定时 | control、Run创建序号/活动唯一约束、TaskEditor | 同机串行、取消、停止、排队超时、运行超时、真实每日时点、暂停、漏跑 | 完成 |
| C06/M3 环境管理 | agent runtime环境操作、backend环境快照、EnvironmentReport | 缺包检查、独立venv创建、超时；真实运行返回解释器路径与prepared_python一致 | 完成 |
| C07/M4 通知与页面 | notifications、ChannelEditor/NotificationsPage、总览 | 加密/签名/SSRF/业务错误/有限重试；成功默认关、主动停止取消不群告警 | 完成，真实群未验证 |
| C08/C09/C10/M5 试点恢复 | tests/integration、frontend/e2e、Docker配置、启动脚本 | 真实PG/Chrome/Win11进程；中断补传、重启不重跑、升降与备份恢复、容器冒烟 | 本机试点完成 |

主要变更集中在 `apps/backend/`、`apps/agent/`、`apps/frontend/`、`packages/protocol/`，以及本轮集成测试、示例、部署配置和文档。实际协议见 [API_CONTRACT](../../../apps/backend/API_CONTRACT.md)，边界取舍见 [ADR-0003](../../decisions/0003-local-platform-pilot.md)。每个工作包的详细用例见后端验证、前端验证、执行端测试文件和 [实施计划](plan.md)。

## 二、测试证据

环境：当前Windows11、Python3.12.7、Node24、pnpm11.9、Docker Desktop/Linux PostgreSQL17.12、Chrome和Edge。Linux后端镜像内Python3.12.16，验证同一锁文件。数据库测试使用随机schema；浏览器测试使用合成账号/隔离脚本/临时state。钉钉仅Mock不可用外部HTTP边界，核心数据库、Windows进程、环境和结果处理均真实执行。

以下命令在仓库根目录执行（子模块记录另有cwd说明）；均为实际执行，退出码0，除明确列出的模板跳过项外无失败或跳过。

| 命令 / 检查 | 实际结果 |
| --- | --- |
| `uv run --project apps/agent --frozen --extra desktop pytest apps/agent/tests -q` | 205通过，50.27秒；含真实Windows进程/互斥/准备/超时 |
| `uv run --project packages/protocol --frozen pytest packages/protocol/tests -q` | 54通过 |
| `uv run --project apps/backend --frozen pytest apps/backend/tests -q`（显式隔离DB变量） | 87通过，39.78秒；含真实PG事务/并发/迁移/通知边界 |
| `pnpm --dir apps/frontend test` | 51通过，含原26项回归 |
| `pnpm --dir apps/agent/desktop-ui test` | 24通过 |
| `pnpm --dir apps/frontend test:e2e`（Chrome） | 3条真实场景通过，3.4分钟；设备监控、完整任务主线、故障恢复 |
| `pnpm --dir apps/frontend exec playwright test e2e/platform.spec.ts` | 最后通知线程变更后再复验2条新增场景，2通过，3.5分钟 |
| `apps/backend/.venv/Scripts/python.exe -m pytest tests/integration/test_m1a_backup.py tests/integration/test_m1a_fixture_cleanup.py -q` | 4通过，17.94秒；真实逻辑备份恢复与夹具清理 |
| `node apps/frontend/scripts/verify-browser.mjs` | 1440/390宽度六页面、表单/键盘交互通过；主线另查看真实截图 |
| 各Python模块ruff/mypy与wheel构建；两个Vue typecheck/build | 通过；backend格式检查38文件、mypy28模块；agent27模块、protocol3模块 |
| `pnpm --dir apps/frontend exec tsc --noEmit -p tsconfig.e2e.json` | E2E类型检查通过 |
| `docker build -f config/deploy/Dockerfile.backend -t autojobs-server:local .` | 最新Linux API/control镜像构建成功 |
| `docker build -f config/deploy/Dockerfile.frontend -t autojobs-console:local .` | 最新Linux网页/代理镜像构建成功 |
| `apps/backend/.venv/Scripts/python.exe tests/integration/verify_container_stack.py`（PYTHONUTF8=1） | 新Linux容器数据库迁移、非root API、control、网页代理、真实登录/五类查询通过，清理自有测试卷 |
| `python scripts/check_project.py`；`python -m unittest discover -s tests/unit -v`；compileall | 模板检查通过；27项中24通过、3因系统不支持创建符号链接跳过；编译通过 |
| PowerShell AST解析；`scripts/start_local.ps1` | 脚本语法通过；真实数据库版本检查、后台进程启动、HTTP就绪通过 |
| `scripts/start_local.ps1`重复调用；`scripts/stop_local.ps1`后再次启动 | 重复启动拒绝接管；自身进程停止/重启通过；两账号登录、设备在线空闲、运行历史保留 |
| 本机额外依赖验收：独立空venv、通过真实API检查/准备/运行 | 缺packaging检查失败→真实安装packaging26.3成功→脚本实际导入并返回版本；基础环境仍缺包，未被修改；[脱敏证据](dependency-acceptance.json) |

完整模块证据：[后端](../../../apps/backend/VERIFICATION.md)、[前端](../../../apps/frontend/verification/platform-results.md)、[执行端](../../../apps/agent/README.md)。测试首次失败、修复和独立复验见 [审查记录](review.md)。上述数量不能相加当作互不重叠的测试数，最后增量测试复用了相关用例。

本机public迁移已实际执行至`0002_platform`。升级前保存public逻辑备份，并逐项比较迁移前后两账号的ID/用户名/密码哈希及一台设备ID/凭据哈希，完全一致。没有输出或修改这些秘密。当前启动位置和最终验收步骤见 [运行手册](../../runbooks/platform-local-acceptance.md)。

交付时本机保留四个带“验收示例”名称的任务：表格汇总、异常返回、排队与停止、依赖准备。前两个实际执行分别得到成功/预期业务失败；第三个只创建未运行；第四个实际验证缺依赖、独立安装和使用新解释器导入依赖。所有示例定时关闭，排队和运行中数量均为0；未配置或调用真实机器人。依赖准备额外验收通过本地会话内Python/API脚本执行，明细结果由中台真实运行记录提取为脱敏证据，不计入pytest数量。

## 三、问题风险

独立AI审查发现的受管解释器复检、成功结果类型、FIFO同刻排序、外部异常响应等问题已修复，已验证范围无未关闭P0/P1。所有相关失败用例均复验，没有删除测试、降低断言或扩大跳过。

- 非阻断P2：现有Starlette TestClient的httpx弃用提示；不为消警告升级核心依赖。历史worker PermissionError根因未确认，有界共享冲突重试已验证，需持续观察长期运行。
- 当前环境准备能识别声明的Python/包/文件/浏览器路径并创建独立venv安装声明依赖；不安装Python本体，不承诺浏览器安装、驱动匹配、扫码/验证码或登录态修复。
- 未验证：真实钉钉群送达、真实业务网站/数仓结果、整机锁屏/注销/重启、Win10、阿里云域名/TLS、生产容量及外部漏洞库全仓扫描。用户指定本轮Win11，不以Win11结果冒充Win10认证。
- 当前不自动清理历史版本/日志，没有托盘或登录后自动启动；重启后按手册启动。浏览器关闭不影响worker。
- 新增迁移降级会删除任务/运行/通知表，不可作为有业务数据后的无损回滚。恢复旧备份后须先禁止派发并核对本机账本；未知占用不能强制释放后自动重跑。

## 四、质量状态

| 项目 | 状态 |
| --- | --- |
| Codex开发完成 | 是，首版本地范围完成 |
| 测试计划/用例已生成 | 是，矩阵及模块/真实链路自动化均保留 |
| 自动化测试已执行 | 是，结果见上表 |
| 人工验证已执行 | 未执行用户人工验收；Codex浏览器/截图检查不算人工验收 |
| 剩余未验证项 | 真实渠道/业务、整机交互、云端生产和长期容量等见第三部分 |
| 独立复核通过 | AI交叉复核通过，发现项已修复并复验；不是人工评审 |
| CI通过 | 未执行远程CI |
| 开发最终确认 | 等待用户最终测试验收 |
| 人工代码评审通过 | 未执行 |
| 允许发布 | 可进入本机用户验收；未批准生产发布 |

AI自检结论：**有条件通过**。下一门禁为用户最终测试验收；生产部署另行验证。**Codex自检通过不等于开发自测确认、人工代码评审、CI验证或发布审批通过。**
