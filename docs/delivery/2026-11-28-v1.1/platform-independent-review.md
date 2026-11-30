# 1.1 平台独立复核：删除、定时与通知

复核日期：2026-11-28，Windows 11。本次为独立审查模式，只读检查源码与执行针对性测试；唯一写入为本报告。基准 `d8c2458b6cec7db0acf929cb0848c3a900fb58a1`，复核当前未提交的 1.1 工作树。不执行生产操作、真实钉钉投递、数据库迁移或 Git 提交。

## 结论

在下述范围及证据内，未发现新的可复现 P0/P1/P2 缺陷。代码复核通过；整版交付仍须由主线完成最终 PostgreSQL 回归。真实钉钉展示、生产调度负载、现场电脑和生产升级未验证，不能以本次复核代替这些结果。

主线此前真实 PostgreSQL 回归的 `suppressed` 通知将 `next_attempt_at` 写为 null 的缺陷，已核对当前修复：保留数据库非空字段，仅在 `delivery_view` 为该终态输出 null，避免显示不会执行的重试时间；不需要变更表结构。该修复的真实数据库复验由主线执行，本报告不把尚未取得的复验结果标记通过。

## 追踪与审查依据

| 工作包 | 主要实现 | 复核结果与边界 |
| --- | --- | --- |
| V11-02 删除任务 | `api/task_deletion_routes.py`、`services/task_deletion.py`、`services/tasks.py`、`api/operation_routes.py`、`control.py`、`DeleteTaskDialog.vue`、`TaskDetail.vue`、`TasksPage.vue` | 后端沿用管理员/CSRF；Task 行锁与 submit/control 使用一致；存在 queued/starting/running/stopping/reconciling 拒绝删除。删除写 JSON 标记、停定时，任务列表/统计/调度排除，重复删除不重复审计。没有物理清理版本、运行与文件；运行详情前端只依赖 Run API，不要求已删除任务仍可读取。确认弹窗、提交中防重复、错误保留和返回刷新均有组件验证。删除与提交真实并发交错没有在本次独立审查另行执行，不推测性能结论。 |
| V11-06 Cron | `services/schedules.py`、`api/operation_models.py`、`services/tasks.py`、`control.py`、`taskForm.ts`、任务编辑/列表组件 | 五段数字 Cron 的范围、列表、步长、0/7 周日；上海时区和严格下一时点；日/周 OR，只有完整 `*` 不受限，与页面文字一致。无效及不可能日期后端拒绝；保留旧每日和旧客户端省略新字段行为；查找以日期为单位并有八年界限。保存后计划、筛选、暂停及恢复的真实 PG 用例已检查，实际执行归属主线。 |
| V11-04 检查静默 | `services/notifications.py`、`services/dispatch.py`、`control.py`、`platformContracts.ts`、`NotificationsPage.vue` | 搜索全部 notify/enqueue 调用点，运行通知统一进入 notify_run，check 先返回；控制端及派发端待核实路径同样经过该规则。设备离线属于独立事件，保持通知。旧 pending/sending 检查通知在外部调用前转 suppressed，不增尝试次数、不冒充已送达；API 和前端支持该终态。 |
| V11-05 Markdown | `services/notification_format.py`、`services/notifications.py` | 固定标题和字段，业务文本空白归一、HTML/Markdown 转义；仅摘要真实业务 result，不重复协议包装；按 UTF-8 字节限制，截断保留引导。现有脱敏仍执行，发送保持 HTTPS 目标限制、签名、超时、体积/耗时上限、重试与成功回执策略。真实钉钉客户端展示未验证。 |

现有删除用例覆盖全部在途状态、重复并发删除、CSRF/未登录、保留历史、删除后新工作拒绝及定时不再产生运行。现有 Cron PG 用例覆盖保存/暂停/筛选、旧表单、恢复漏跑/当前等待窗口、重复 tick 不重复登记以及非法配置不保存。检查这些测试是证据复核，不等于本审查独立执行了 PostgreSQL。

## 本次独立执行

所有命令在仓库根目录执行。Python 使用现有后端虚拟环境；Vue 使用已有项目工具链，无依赖安装或升级。后端的 10 个数据库用例被 `-k` 明确排除，未冒充执行或通过。

```powershell
$env:PYTHONUTF8='1'
apps/backend/.venv/Scripts/python.exe -m pytest apps/backend/tests/test_schedules.py apps/backend/tests/test_notifications_v11.py -q -k 'cron_next_time or invalid_cron_rejected or normalization_naive_time_and_legacy_daily or task_model_accepts_legacy_and_rejects_invalid_expression or markdown_summary_omits_protocol_and_escapes_business_text or markdown_has_utf8_byte_limit_and_old_notice_is_safe'
```

结果：退出码 0，37 passed / 0 failed / 0 skipped / 10 deselected，0.04 秒。1 条现有 Starlette TestClient 弃用提示，不为消除提示升级依赖。

```powershell
pnpm --dir apps/frontend test -- tests/schedules-v11.test.ts tests/task-deletion.test.ts tests/api.test.ts
```

结果：退出码 0，3 文件、31 passed / 0 failed / 0 skipped，919 ms。覆盖 Cron 表单互斥和非法输入、旧任务字段、列表入口、删除成功刷新/并发按钮保护/失败留页、DELETE CSRF 和空响应、静默通知终态解析。

另查阅 `schedule-evidence.md` 与 `evidence/schedule-e2e.log`：实施方记录真实 Edge/API/隔离 PG 的 Cron 编辑、总览、暂停、删除 1 passed。该 E2E 本审查未重跑，也不把其不包含 control/worker 的流程宣称为真实业务脚本执行验证。

## 质量状态

- 本范围代码与用例独立复核：通过；主线仍需核验并整合。
- 本报告列出的独立自动化：已执行并通过。
- 全部后端真实数据库最终回归：由主线记录，尤其通知静默非空列修复复验。
- 真实钉钉送达/外观、生产负载、现场电脑、生产升级与回滚：本次未验证。
- 人工验收、人工代码评审、CI、发布审批：本次未执行，不能推定通过。

Codex 自检通过不等于开发自测确认、人工代码评审、CI 验证或发布审批通过。

## 追加复核：Cron 星号语义与长周期（2026-11-28）

本节保留前文作为首轮审查记录，并更新 Cron 当前结论。首轮仅核对了当时实现与页面文字一致，遗漏了与 cronie 星号标记行为的兼容核验；主线后续发现并修复这一问题，不能把首轮“未发现”视为该边界正确的证明。

### P1-CRON-STAR：星号步长与日/周交集，已修并独立复验

旧实现仅把完整 `*` 视为星号字段，导致 `0 9 */1 * 1-5` 在周末也可能执行。现实现读取字段是否以 `*` 开头，包括 `*/n`，任一日/周字段带星号标记时使用交集，否则使用并集。该规则与 cronie 的首字符标记及条件判断一致，已独立读取原始来源核实：[entry.c](https://raw.githubusercontent.com/cronie-crond/cronie/master/src/entry.c) 第 239–260 行、[cron.c](https://raw.githubusercontent.com/cronie-crond/cronie/master/src/cron.c) 第 563–565 行。项目为独立 Python 实现，此次没有复制 C 源码或增加运行依赖。

新增三个用例的预期已按日历独立核对，时间统一为 UTC（对应上海 09:00）：

| 表达式 | 起点（不包含） | 正确下一次 | 原因 |
| --- | --- | --- | --- |
| `0 9 */1 * 1-5` | 2026-11-20 01:00 | 2026-11-23 01:00 | 跳过周六、周日 |
| `0 9 */2 * 1` | 2026-11-23 01:00 | 2026-12-07 01:00 | 日从 1 起取步长 2，即奇数日，并且为周一；11 月 30 日为偶数日 |
| `0 9 1 * */1` | 2026-11-20 01:00 | 2026-12-01 01:00 | 星期全选仍是交集，保留每月 1 日条件 |

执行命令：`apps/backend/.venv/Scripts/python.exe -m pytest apps/backend/tests/test_schedules.py -q`，环境先设置 `PYTHONUTF8=1`。结果 exit 0，38 passed / 0 failed / 0 skipped，0.04 秒，现有 TestClient 弃用提示 1 条。UI、操作手册及 API 文案同步为“星号开头（包括步长）时同时匹配”。未重新运行全 PostgreSQL 或 E2E。

### P1-CRON-HORIZON：八年查找上限不覆盖合法交集，待修复验

复核上述修复时发现新的实际缺陷：`services/schedules.py` 的八年查找上限只覆盖普通闰日间隔，不能覆盖日/周交集。当前未关闭前，Cron 本工作包质量状态为**不通过**。

已在现有虚拟环境直接调用 `next_cron` 复现（只计算，不访问数据库或执行任务）：

| 表达式 | 起点（UTC） | 日历正确下一次（UTC） | 当前结果 |
| --- | --- | --- | --- |
| `0 9 */30 2 1` | 2027-02-01 01:00 | 2038-02-01 01:00 | ValueError：未来八年无可执行日期 |
| `0 9 29 2 */7` | 2032-02-29 01:00 | 2060-02-29 01:00 | 同上；29 日与周日相交的合法闰日间隔为 28 年 |

`validate_cron('0 9 */30 2 1')` 也会从固定的 2000 年验证起点错误拒绝合法表达式。对于已经保存的第二种表达式，调度到 2032 年后计算下一时点会抛出异常；当前 `control.serve` 仅在调度扫描处捕获 SQLAlchemyError，ValueError 会退出调度循环。这里的控制进程影响为代码路径分析，未真的运行到该日期或停止服务。

建议使用完整公历 400 年重复周期的有界查找，或经过证明覆盖该交集的等价高效上界；补两个长周期回归和无可能日期的有界耗时检查。与首次语义修复分开记录，不能因 38 个既有测试通过就关闭本缺陷。未在审查中改源码，已交主线处理。

### P1-CRON-HORIZON 修复复验：已关闭（同日追加）

主线已将下一时点计算改为按“年份 → 声明月份 → 候选日”查找，覆盖完整 400 年公历周期，并受 Python 支持的最大年份 9999 约束。日/周交集只枚举声明日期，并集才枚举当月所有日期；两种分支均复查月份天数及日/周匹配。按已排序的年、月、日、时、分找到严格晚于起点的第一个结果。400 年包含 97 个闰年，共 `365 × 400 + 97 = 146097` 天，恰为整周，因此能覆盖本项目不含年份字段的日历/星期组合。最终实现不再使用八年上限。

独立复验新增的 2038、2060 长周期用例及固定 2000 年起点验证成功断言：

```powershell
$env:PYTHONUTF8='1'
apps/backend/.venv/Scripts/python.exe -m pytest apps/backend/tests/test_schedules.py -q
```

结果 exit 0，40 passed / 0 failed / 0 skipped，0.04 秒；现有 TestClient 弃用提示 1 条。

另执行下列只读纯函数探针，使用标准库日历生成期望，不复用被审查实现的解析或下一时点算法：

```python
from datetime import datetime, UTC
from calendar import isleap
from time import perf_counter
from autojobs.services.schedules import next_cron, validate_cron

checks = 0
for weekday in range(7):
    dates = [datetime(year, 2, 1, 1, tzinfo=UTC) for year in range(2000, 2501)
             if (datetime(year, 2, 1).weekday() + 1) % 7 == weekday]
    for start, expected in zip(dates, dates[1:]):
        if start.year > 2400:
            break
        assert next_cron(f"0 9 */30 2 {weekday}", start) == expected
        checks += 1
sundays = [datetime(year, 2, 29, 1, tzinfo=UTC) for year in range(2000, 2501)
           if isleap(year) and datetime(year, 2, 29).weekday() == 6]
max_gap = 0
for start, expected in zip(sundays, sundays[1:]):
    if start.year > 2400:
        break
    assert next_cron("0 9 29 2 */7", start) == expected
    max_gap = max(max_gap, expected.year - start.year)
    checks += 1
assert validate_cron("0 9 */30 2 1") == "0 9 */30 2 1"
print(checks, max_gap)
started = perf_counter()
for _ in range(1000):
    try:
        validate_cron("0 0 30 2 *")
    except ValueError:
        pass
    else:
        raise AssertionError("impossible date accepted")
print(perf_counter() - started)
```

通过 PowerShell 将上述代码传入 `apps/backend/.venv/Scripts/python.exe -` 执行，退出码 0：**414 组日历后继匹配**，涵盖实际 **40 年**闰日周日间隔；**1000 次不可能日期均被拒绝，总 0.255740 秒**。此耗时仅为本机纯函数观察，不是生产调度容量或端到端性能结论。

当前结论：P1-CRON-STAR 与 P1-CRON-HORIZON 均已修复且独立复验通过，前述临时“不通过”状态在本次复验范围内解除。没有改动公共字段或数据库结构；没有修改源码、运行真实任务或调用外部业务。最终全 PostgreSQL、重新构建安装包及整体交付仍由主线核验。现场、生产、人工评审、CI 与发布审批的未验证边界保持不变。
