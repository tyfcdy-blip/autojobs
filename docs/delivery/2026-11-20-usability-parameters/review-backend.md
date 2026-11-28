# 后端参数与定时功能独立审查

日期：2026-11-20；模式：独立审查。审查者未参与本轮后端实现，拥有执行端/协议实现责任。这里只审后端，不以自己实现的协议测试替代后端验证。审查阶段未修改产品代码。

## 范围与基准

分支 `feat/m1-device-monitoring`，基准提交 `179627cfeeae6d3e405dcf7a22f06689ecebad36`，基于当前未提交工作区。检查 `operation_models.py`、`operation_routes.py`、`services/tasks.py`、`services/runs.py`、`services/dispatch.py`、`services/devices.py`、`control.py`、API 契约及参数测试。

审查重点：默认参数/单次覆盖/定时快照、重复请求、旧客户端/旧记录/旧执行端兼容、派发版本门禁、环境迟到回执、事务锁顺序、定时筛选计数及分页、输入校验和通知。未连接生产库；使用现有 conftest 创建独立随机 PostgreSQL schema，退出清理。未启动 8000/5173、Windows worker 或真实外部通知。

## 发现与复现

### B01 / P1：旧客户端修改任务会清空新增默认参数（修复前）

位置：`services/tasks.py::save_task` 与 `operation_models.py::TaskInput.parameters`。TaskInput 默认空数组，save_task 全量写入 `body.model_dump()`，无法区分省略字段与明确清空。旧页面只修改名称或定时而不认识新字段时，原默认参数会丢失，下一次定时使用空参数。

真实 API 复现：创建并上传隔离测试任务，配置 3 个参数，随后 PUT 原有字段和新名称，不携带 parameters。实际 `HTTP 200; before_count=3; after_count=0`。已通知后端作者。要求：更新时省略该新增字段保留旧值；明确 `[]` 清空；创建省略仍为空。回归须同时覆盖环境报告不因省略而误失效。

### B02 / P1：环境回执实际锁顺序仍与入队相反（修复前）

位置：`api/operation_routes.py::event` 的 `authenticate_device(lock=True)` 先取得 Device 锁，然后 `dispatch.receive_event` 再取得 Task 锁。仅在 Service 内改成 Task→Device→Run，不能改变路由已持有的锁。另一事务持 Task 锁创建 Run 时，外键检查需要 Device 的 KEY SHARE 锁，形成死锁。

两次确定性复现：Session A 先 `get_task(lock=True)`；线程 B 通过真实 HTTP 环境完成事件获得 Device 锁，并发出同步信号；A 调用 `enqueue()` 并 flush。实际入队成功，环境事件 HTTP 503；engine handle_error 捕获 PostgreSQL SQLSTATE `40P01`（deadlock_detected）。并非根据源码推测。旧并发测试没有固定锁交错，偶然通过不能覆盖此问题。

要求：实际取得 Task 锁前不得持 Device 锁；调整后仍须在带锁状态重新鉴权及检查撤销，且使用 populate_existing 刷新 SQLAlchemy identity map，不能通过去掉鉴权锁引入撤销竞态。加入确定性锁交错及撤销竞态测试后独立复验。

## 已核查的其他行为

- 参数边界复用共享模型，环境 check/prepare 使用独立入参，拒绝单次覆盖字段；无新增数据库表或迁移。
- 配置和快照使用已有 JSONB；深复制默认值和覆盖值，历史缺字段返回空数组。重复 request_id 保留首次快照，显式覆盖不同则返回冲突。
- 无参命令省略新字段；有参手动提交拦截旧端，定时留失败记录并继续扫描；派发再次检查版本。已授权轮次遇降级不贸然释放占位。
- 定时筛选在 SQL 执行后计数、分页，未只筛选当前前端页；没有加入与本次无关的框架、依赖或调度规则。
- 参数变化使环境报告失效，回执比对版本/设备/Python/参数；但其事务保证须待 B02 修复复验。

## 证据与当前状态

复现使用 `apps/backend/.venv/Scripts/python.exe -` 执行隔离 schema 脚本；输入复用 `conftest` 的 app/config/Clock 及 `test_platform` 建任务辅助函数，无外部 mock 替代数据库和 HTTP。两次复现命令退出码均 0；实际故障分别为参数丢失和事件 HTTP 503/SQLSTATE 40P01。测试密码仅为仓库测试值，数据库连接字符串未输出。

修复前结论：**不通过**，B01/B02 未关闭。最终复验结果将在下面追加；不得以已有全量测试数字覆盖确定性失败。人工评审、CI、发布审批不在本次独立复核范围内。Codex 自检通过不等于开发自测确认、人工代码评审、CI 验证或发布审批通过。

## 修复后独立复验

后端作者修复后，本审查者重新检查实际代码及测试，没有代改产品实现：

- B01 已关闭：`save_task` 根据 `model_fields_set` 区分字段省略，更新时沿用旧参数；显式 `[]` 仍清空。环境失效比较采用最终合成配置，省略字段不再误清报告。
- B02 已关闭：路由不提前锁设备；Service 先无锁身份/归属检查，再 Task 锁，再带锁二次身份校验，最后锁 Run。二次 `authenticate_device` 使用 `populate_existing=True` 刷新之前加载的 Device，保留撤销安全边界。实际锁顺序已核对全部事件调用路径。
- 新增确定性回归用真实 SQL 事件观察 B 事务开始等待 Task 后，再由 A 入队或撤销；分别断言 HTTP 200 和 401。撤销后原运行未被成功回填，任务环境保持空。这不是仅靠随机线程竞争的并发测试。

实际命令（工作目录 `D:\codex\autojobs\apps\backend`，连接字符串只注入进程环境，不打印）：

```powershell
$env:AUTOJOBS_TEST_DATABASE_URL = (Get-Content -LiteralPath ../../data/tmp/m1a-database-config.json -Raw | ConvertFrom-Json).url
uv run --no-sync pytest tests/test_task_parameters.py tests/test_concurrency.py tests/test_devices.py -q
```

结果：退出码 0，**31 通过、0 失败、0 跳过，15.43 秒**。包含旧 PUT 兼容、两种确定性锁交错、版本门禁、参数快照与幂等、迟到环境回执、跨页定时过滤、并发心跳、撤销与设备接口回归。原参数测试修复前独立执行为 20 通过、0 失败（8.98 秒），作为缺陷前证据保留，不与修复后数量相加冒充用例总数。

存在 1 条既有 Starlette/httpx 弃用警告；本轮未升级框架或依赖，测试实际成功。未对云端负载或真实执行电脑做性能承诺。数据库无 schema/历史数据迁移，发布回滚与离线执行端升级由主线集成报告确认。

最终后端独立复核结论：**通过**。本次范围内未发现剩余 P0/P1/P2；两项 P1 均有确定性失败证据、产品修复与独立复验。此结论仅覆盖后端本轮范围，不替代全平台 E2E、Win10 验证、人工代码评审、CI 或发布审批。
