# V11-03 共享环境独立复核

日期：2026-11-28。模式：独立审查。范围按总计划 L3；基准 `d8c2458b6cec7db0acf929cb0848c3a900fb58a1`，审查工作树中的 1.1 实现。仅阅读源码、差异与已有证据，执行本地针对性验证；未修改业务源码、运行全套数据库、提交、推送或部署。唯一新增文件为本报告。

## 结论

审查范围内未发现可确认的 P0/P1/P2 缺陷。独立复核有条件通过；主线最终联合回归和真实执行电脑、真实依赖源验证仍需分别记录，不能以本报告替代。

| 验收项 | 核验实现与证据 | 结论 |
| --- | --- | --- |
| 同任务跨版本复用 | Agent `task_environments.py` 用任务与规范化基础 Python 摘要定位；中台 `invalidate_report` 只清版本检查结果而保留绑定 | 路径不依赖版本号；代码/参数更新不会主动删除已准备环境 |
| 旧环境原位复用 | 本机成功准备账本、task/base Python、原始 run 摘要目录、就绪结果、python.exe 和 pyvenv.cfg 核对一致后登记原目录 | 不搬移 Windows venv；丢失证据/不一致会拒绝，不猜测认领 |
| 归属与路径边界 | 受管目录限定在 state/environments 的直接子目录；`require_plain_path` 拒绝链接/junction；旧目录登记每次核验原运行证据 | 11 个归属测试独立执行通过，包括跨任务路径、缺失文件、坏登记及 junction |
| 未满足依赖才安装 | `runtime._prepare` 用目标环境探测当前声明，按缺失/版本不匹配组件挑选清单；`prepare_environment` 不带无条件 upgrade/uninstall | 真实 venv 自带 pip 的版本复用测试可作为已满足依赖证据；实际外部包源安装未独立验证 |
| 部分失败与旧版本 | 安装进程受既有 Job/停止/超时管理；失败提示共享环境可能已变化；每轮业务仍按被冻结清单复检 | 未声称 pip 事务性回滚；旧版本冲突时不能直接运行业务 |
| 设备/Python 与报告隔离 | 配置变更清环境绑定；`record_environment` 校验设备/基础 Python，再校验版本与参数；绑定与报告按入队顺序保护 | 迟到报告不会跨当前设备/基础 Python 恢复绑定；旧版本报告不会标记新版本就绪 |
| 排队时准备完成 | `dispatch.command` 只在首次 queued→starting 时解析新绑定；之后保持已保存快照 | 同一命令重领不会因后来环境准备变动而改变已发协议 |
| 旧端与冻结协议 | 没有新命令字段，版本仍通过现有 RunCommand/TaskManifest；旧 prepare 结果兼容 | 完整共享准备需升级执行端；旧端行为不被误报成新实现 |

## 本次独立执行

环境为仓库现有 Windows/Python 3.12 虚拟环境；设置 `PYTHONUTF8=1`。使用合成临时数据，不访问真实业务或外部包源。为避免与主线 Worker 全机锁测试争用，没有重复运行 Worker 整套或启动 PostgreSQL。

| 命令（仓库根目录） | 退出码 | 实际结果 |
| --- | --- | --- |
| `apps/agent/.venv/Scripts/python.exe -m pytest apps/agent/tests/test_task_environments.py -q` | 0 | 11 passed，0 failed，0 skipped；0.52 秒 |
| `apps/backend/.venv/Scripts/python.exe -m pytest apps/backend/tests/test_task_environment_reports.py -q` | 0 | 4 passed，0 failed，0 skipped；0.01 秒；1 条既有 Starlette TestClient/httpx 弃用提示 |
| `apps/agent/.venv/Scripts/python.exe -m mypy --config-file apps/agent/pyproject.toml apps/agent/src/autojobs_agent/runtime.py apps/agent/src/autojobs_agent/task_environments.py apps/agent/src/autojobs_agent/prepare_environment.py apps/agent/src/autojobs_agent/journal.py` | 0 | 4 个源文件通过 |
| `apps/backend/.venv/Scripts/python.exe -m mypy --config-file apps/backend/pyproject.toml apps/backend/src/autojobs/services/task_environments.py apps/backend/src/autojobs/services/runs.py apps/backend/src/autojobs/services/dispatch.py` | 0 | 3 个源文件通过 |

同时阅读了环境工作包的 `environment-evidence.md`、7 个 PG API 用例和环境操作/远程执行测试。工作包记录的 88 项 Agent 回归及其 PostgreSQL 结果属于实施者证据，未冒充本次独立重跑结果。最终 PG 结果以主线联合报告为准。

## 验证边界与发布风险

- 未在真实包源安装 pydantic 等业务依赖，未制造真实下载断网、依赖解析冲突或磁盘耗尽；源码有有限 pip 重试/时限及失败处理，但真实外部故障恢复仍需验证。
- 未验证两台现场执行电脑的旧环境目录、成功准备账本和配对状态是否完整；不因合成旧账本测试通过而推定现场迁移必然成功。
- 共享环境安装可能替换包或其依赖。回退代码不会自动撤销这些文件变更；回退脚本版本后必须复检匹配声明。
- 没有执行生产数据库、部署、人工评审、CI 或现场验收。独立复核状态只表示上述源码和本地证据审查，不表示允许生产发布。

Codex 自检通过不等于开发自测确认、人工代码评审、CI 验证或发布审批通过。
