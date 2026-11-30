# V11-06 Cron 与任务删除界面接入证据

日期：2026-11-28。模式：全过程开发。沿用主计划 L3 分级和本地隔离验证边界。工作分支 `codex/v1.1`，基准 `d8c2458b6cec7db0acf929cb0848c3a900fb58a1`。本工作包未提交、推送或部署。

以下原始记录保留首轮实施和测试的当时状态；Cron 星号步长规则随后修正，当前规则及最终截图请以后文“后续修正与最终复验”为准。

## 实现与用例追踪

| 任务 | 实现位置 | 用例与结果 |
| --- | --- | --- |
| 数值五段 Cron、上海时区、下一计划 | `services/schedules.py`、`api/operation_models.py`、`services/tasks.py`、`control.py` | `tests/test_schedules.py`：35 通过，覆盖步长/列表/区间、周日 0/7、日周 OR、凌晨、闰年及世纪八年间隔、非法/不可能日期、长度和旧每日兼容 |
| 保存、开启/暂停、已配置定时筛选、总览计数 | `services/tasks.py`、`api/operation_routes.py` | `tests/test_schedule_v11.py`：新增 3 个真实 PostgreSQL 用例，交主线统一执行；本工作包的真实浏览器验证已覆盖保存、下一时点、总览和筛选 |
| 旧客户端省略字段不清空 Cron | `services/tasks.py`、`platformContracts.ts`、`taskForm.ts` | 后端模型单元和 Vue 组件通过；真实 PostgreSQL 旧表单用例交主线统一执行 |
| 表单每日/Cron 切换互斥、列表表达式和直接启停 | `TaskEditor.vue`、`TasksPage.vue`、`TaskDetail.vue` | `tests/schedules-v11.test.ts` 与现有全组件共 131 通过；`e2e/schedule-v11.spec.ts` 真实 API + PostgreSQL + Edge 流程 1 通过 |
| 删除按钮和确认后返回/刷新、已删除任务过滤 | `TaskDetail.vue`、`TasksPage.vue`、`services/tasks.py`、`api/operation_routes.py`、`control.py` | 组件和真实浏览器删除流程通过；后端删除服务/API 及专项测试由主线实现验证 |
| 保留任务环境绑定、仅使旧检查报告过期 | `services/tasks.py` 调用 `task_environments.invalidate_report` | 上传及改参数保留已准备环境；换电脑/基础 Python 清空。环境专项由环境工作包验证 |
| 离线通知调用 Markdown 格式器、检查静默分支 | `control.py` | 保留主线 `notify_run` 逻辑；使用 `device_offline_message`，阈值和去重未变；通知专项由主线验证 |

Cron 支持 `*`、逗号、数字区间和步长，最长 160 字符，不支持秒、英文月份/星期、`L/W/#/?`。日和周同时受限使用 OR；仅原样 `*` 是不受限字段，界面已明确说明。按日期遍历，查找上限八年；无可执行日期拒绝保存。未新增依赖、未改表结构。旧任务无新增字段默认每日。

## 实际执行

Windows 11；后端现有 Python 3.12 虚拟环境；中台现有 pnpm/Vue/Playwright 工具链。

| 命令 | 结果 |
| --- | --- |
| `apps/backend/.venv/Scripts/python.exe -m pytest apps/backend/tests/test_schedules.py -q` | exit 0，35 passed / 0 failed / 0 skipped；现有 FastAPI TestClient 弃用提示 1 条 |
| `apps/backend/.venv/Scripts/python.exe -m mypy --config-file apps/backend/pyproject.toml apps/backend/src/autojobs/services/schedules.py apps/backend/src/autojobs/services/tasks.py apps/backend/src/autojobs/api/operation_models.py apps/backend/src/autojobs/api/operation_routes.py apps/backend/src/autojobs/control.py` | exit 0，5 源文件通过 |
| `apps/backend/.venv/Scripts/python.exe -m ruff check --config apps/backend/pyproject.toml apps/backend/src/autojobs/services/schedules.py apps/backend/src/autojobs/services/tasks.py apps/backend/src/autojobs/api/operation_models.py apps/backend/src/autojobs/api/operation_routes.py apps/backend/src/autojobs/control.py apps/backend/tests/test_schedules.py apps/backend/tests/test_schedule_v11.py` | exit 0；初次发现 2 个测试文件导入排序问题，修复后通过 |
| 同上文件集 `python -m ruff format --check --config apps/backend/pyproject.toml ...` | exit 0，7 文件已格式化 |
| `pnpm --dir apps/frontend typecheck` | exit 0；首次新枚举推断为 string 导致类型报错，增加 `as const` 后复验通过 |
| `pnpm --dir apps/frontend test` | exit 0，10 文件 / 131 passed / 0 failed / 0 skipped |
| `pnpm --dir apps/frontend build` | exit 0，生产构建成功 |
| `$env:AUTOJOBS_E2E_BROWSER_CHANNEL='msedge'; pnpm --dir apps/frontend test:e2e e2e/schedule-v11.spec.ts` | 首次 exit 1：原本地 54329 PostgreSQL 未运行，夹具启动超时后清理等待也超时；不计通过。确认进程已退出、端口释放后，换自有临时 PG 17.12 容器复验 exit 0，1 passed / 0 failed / 0 skipped，9.6s |
| `git diff --check -- <本工作包已跟踪文件>` | exit 0；仅已有换行转换提示 |

真实 E2E 使用独占 Docker PostgreSQL 17.12，绑定本机 54329、随机密码和独立临时配置；夹具创建/清理独立 schema。执行后检查容器归属标签并删除自有容器和匿名卷，不修改原开发卷。运行日志：[`evidence/schedule-e2e.log`](evidence/schedule-e2e.log)。截图：[`screenshots/cron-editor.png`](screenshots/cron-editor.png)，已查看，字段/帮助文字/提交按钮完整可见。该 E2E 无 control/worker，不执行业务脚本；真实调度恢复/漏跑/幂等由新增 PostgreSQL 测试覆盖并交主线执行。

## 质量状态与边界

本工作包开发完成，测试计划和用例已生成，以上自动化已执行；无已知未关闭 P0/P1。首次环境阻塞和类型/格式问题已如实记录并复验。主线最终 PostgreSQL 回归、独立复核、CI、现场人工验收、人工代码评审和发布审批尚需分别记录；本工作包不据此宣称允许发布。服务端与前端需同步升级，旧版服务端不识别 Cron，回滚前应停用 Cron 定时并保存配置。

Codex 自检：有条件通过，待主线真实调度回归与独立复核。Codex 自检通过不等于开发自测确认、人工代码评审、CI 验证或发布审批通过。

## 后续修正与最终复验

同日主线补齐与 cronie 的 `DOM_STAR` / `DOW_STAR` 行为兼容：`parse_cron` 判断日、周字段是否以 `*` 开头（`startswith("*")`），包括 `*/n`。**任一字段以 `*` 开头时，日和周必须同时匹配（AND）；否则满足任一（OR）。** 此规则替代首轮“只有原样 `*` 不受限”的实现和说明。前端帮助文字已同步。主线反馈新增 3 个纯回归后共 38 通过；该次纯回归及独立复核由主线分别留证，本工作包不将它混入首轮 35 的统计。

修正后仅复跑既定 Cron 真实浏览器用例，未重复已经通过的 3 个平台/参数全链路用例。运行命令仍为：

```text
AUTOJOBS_E2E_BROWSER_CHANNEL=msedge
pnpm --dir apps/frontend test:e2e e2e/schedule-v11.spec.ts
```

沿用独占临时 PostgreSQL 17.12、真实 API 与 Edge。`AUTOJOBS_E2E_EVIDENCE_DIR` 指向 `docs/delivery/2026-11-28-v1.1/screenshots/cron-final`；只为该 E2E 增加可覆盖的截图目录，断言保持原样。结果 **exit 0，1 passed / 0 failed / 0 skipped，9.4 秒**。该用例复验 Cron 编辑保存、下一计划、总览入口、暂停筛选、删除与列表刷新；星号步长计算边界属于主线纯回归覆盖。

最终日志：[evidence/cron-final-e2e.log](evidence/cron-final-e2e.log)。当前截图：[screenshots/cron-final/cron-editor.png](screenshots/cron-final/cron-editor.png)，已查看并确认展示修正后的日周规则；首轮截图保留作历史证据。自有临时 PG 容器和匿名卷已删除；5173/8000/54329 监听、测试容器和夹具进程检查均为 0，见 [evidence/cron-final-e2e-cleanup.json](evidence/cron-final-e2e-cleanup.json)。
