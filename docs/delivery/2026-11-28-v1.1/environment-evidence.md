# V11-03 任务共享环境实现与本地证据

日期：2026-11-28。基准：`d8c2458b6cec7db0acf929cb0848c3a900fb58a1`，分支 `codex/v1.1`。模式：全过程开发。等级沿用总计划 L3；仅本地 Windows 和隔离 PostgreSQL，无生产操作、无提交推送。

## 实现与用例对应

| 验收 | 实现 | 直接用例与结果 |
| --- | --- | --- |
| 同任务跨版本、参数变更保留环境 | 后端 `task_environments.py`、`runs.py`、`dispatch.py`；`tasks.py` 由定时工作包调用 `invalidate_report` | `test_environment_reuse_after_new_version_and_parameters`，真实 PostgreSQL 通过 |
| 排在准备之后的检查首次派发读取最新绑定，随后指令冻结 | `dispatch.command` | `test_environment_reuse_for_queued_check_after_prepare`，真实 PostgreSQL 通过 |
| 电脑/基础 Python 隔离；迟到报告不能覆盖当前配置或更新的绑定 | `record_environment`、`bound_python` | API 基础 Python 切换、旧版本 prepare、旧参数 check 通过；新增基础 Python 切换后迟到 prepare 交最终联合 PG 回归；4 个服务边界单测通过 |
| 新版本不重装满足版本的依赖；旧排队版本冲突明确失败 | Agent `runtime.py`、`prepare_environment.py` | 真实新建 venv 后以自带 pip 分发包验证版本复用，更新代码后 check/prepare 不安装；缺包与旧版本冲突明确 `ENVIRONMENT_NOT_READY`，通过 |
| 旧受管环境原地认领，不能认领共享环境或越界 | Agent `task_environments.py`、`journal.py` | 同任务/基础 Python 的成功 prepare、原始运行目录摘要、真实文件存在；错误归属、丢失文件、坏 JSON、另一个任务环境、缺少原始证据、Windows junction 均拒绝；通过 |
| 只读检查不触发安装、不启动业务 | Agent 环境操作 | 环境检查用例及业务脚本故意抛错哨兵，均通过 |
| check 的待核实事件不通知 | `dispatch.receive_event` 调用统一 `notify_run` | `test_environment_reuse_check_reconciling_is_silent`，真实 PostgreSQL 通过 |

新受管环境按任务和基础解释器的摘要固定目录；已发布旧环境通过本机成功准备账本原地认领，不搬移或复制 venv。环境绑定与检查报告分开保留，上传/参数变更只让报告失效。每轮业务仍按冻结 manifest 复检；不会自动为业务运行修改依赖。

准备操作仅将缺失/不满足版本的清单项传给 pip，没有无条件 upgrade 或卸载步骤。共享环境准备可能发生部分安装，失败消息及报告失效如实提示重新检查。已满足依赖不会重新安装；显式要求改变版本可能由 pip 进行相应替换及依赖解析。

## 执行证据

在仓库根目录执行，Python 使用仓库既有虚拟环境。

1. `apps/agent/.venv/Scripts/python.exe -m pytest apps/agent/tests/test_task_environments.py apps/agent/tests/test_environment_operations.py apps/agent/tests/test_remote_execution.py apps/agent/tests/test_journal.py -q`
   - 退出码 0；88 passed，0 failed，0 skipped；22.99 秒。真实 Windows venv、进程/Job、SQLite 和 junction；远程 HTTP 用既有测试假接收端隔离。
2. `apps/backend/.venv/Scripts/python.exe -m pytest apps/backend/tests/test_task_environment_reports.py -q`
   - 退出码 0；4 passed，0 failed，0 skipped。服务边界对象单测，不使用替代数据库。
3. PowerShell 设置 `$env:PYTHONUTF8='1'` 与 `$env:PYTEST_ADDOPTS='-k environment_reuse --ignore=apps/backend/tests/test_task_deletion.py'`，随后执行 `apps/backend/.venv/Scripts/python.exe tests/integration/verify_postgres_compatibility.py --evidence-dir data/tmp/v11-environment-pg-20261128-2`。
   - 退出码 0；6 passed，159 deselected，0 failed；PostgreSQL 17.11；普通角色验证通过，其他测试库内容未变化，测试容器清理成功。输出见该目录 `results.json` 和 `backend-tests.log`。
   - 首轮相同筛选未排除其他工作包的编辑中删除测试，因 `TestClient` 未定义而收集失败，0 个用例执行。原始记录保留于 `data/tmp/v11-environment-pg-20261128`。主线随后修复，以上 `--ignore` 仅用于当时独立环境工作包验证；最终回归必须包含删除用例，不能以此次筛选替代。
4. Agent 四个源文件（runtime、prepare_environment、task_environments、journal）和两份环境测试 Ruff 通过；四源文件 mypy 退出码 0。
5. 后端三服务文件（task_environments、runs、dispatch）及两份新增环境测试 Ruff 通过；三服务文件 mypy 退出码 0。既有文件 `git diff --check` 退出码 0，仅行尾转换提示。

静态检查完整命令：

```powershell
apps/agent/.venv/Scripts/python.exe -m ruff check apps/agent/src/autojobs_agent/runtime.py apps/agent/src/autojobs_agent/prepare_environment.py apps/agent/src/autojobs_agent/task_environments.py apps/agent/src/autojobs_agent/journal.py apps/agent/tests/test_task_environments.py apps/agent/tests/test_environment_operations.py
apps/agent/.venv/Scripts/python.exe -m mypy --config-file apps/agent/pyproject.toml apps/agent/src/autojobs_agent/runtime.py apps/agent/src/autojobs_agent/task_environments.py apps/agent/src/autojobs_agent/prepare_environment.py apps/agent/src/autojobs_agent/journal.py
apps/backend/.venv/Scripts/python.exe -m ruff check --fix --config apps/backend/pyproject.toml apps/backend/tests/test_task_environment_reports.py apps/backend/tests/test_environment_reuse.py apps/backend/src/autojobs/services/task_environments.py apps/backend/src/autojobs/services/runs.py apps/backend/src/autojobs/services/dispatch.py
apps/backend/.venv/Scripts/python.exe -m mypy --config-file apps/backend/pyproject.toml apps/backend/src/autojobs/services/task_environments.py apps/backend/src/autojobs/services/runs.py apps/backend/src/autojobs/services/dispatch.py
git diff --check -- apps/agent/src/autojobs_agent/runtime.py apps/agent/src/autojobs_agent/journal.py apps/agent/src/autojobs_agent/prepare_environment.py apps/agent/tests/test_environment_operations.py apps/backend/src/autojobs/services/dispatch.py apps/backend/src/autojobs/services/runs.py
```

第一次 mypy 发现局部变量重复标注，已修复后复验；第一次新增测试 Ruff 发现导入顺序，已修复后复验。

## 边界、回滚和质量状态

- 无 DDL、第三方依赖升级或新命令协议字段；旧执行端不会收到其禁止的额外字段。完整共享准备行为需要升级执行端。旧端仍按原方式准备不同目录，服务端保持协议兼容。
- 此次真实 venv 用内置 pip 验证依赖满足/版本不满足，不联网安装 pydantic 或其他业务依赖。真实包源故障、代理、真实业务与两台生产执行电脑尚未验证。
- 对失去登记/原始账本证据、已删除或被重解析目录替代的旧环境拒绝猜测认领；需维护人员恢复证据或建立新的受管环境。不会触碰执行端自身 `.venv`、系统 Python 或任意共享目录。
- 代码回滚不等于撤销已执行 pip 对共享环境的变更；回滚业务版本仍须按其依赖清单复检，必要时由准备操作恢复匹配依赖。不能宣称安装失败后原共享环境保持不变。
- 工作包开发和针对性自动化完成；最终跨工作包 PG/API、Vue、完整 Agent、独立复核由主线统一记录。人工验证、CI、开发最终确认、人工代码评审和发布许可均未执行/未获得。
- 工作包 AI 自检：有条件通过；最终整合及现场边界未验证。Codex 自检通过不等于开发自测确认、人工代码评审、CI 验证或发布审批通过。
