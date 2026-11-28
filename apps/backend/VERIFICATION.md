# M1A 后端工作包验证记录

日期2026-11-20，模式全过程开发，等级L3（认证、数据库与并发）。基准分支 `feat/m1-device-monitoring`，提交 `179627cfeeae6d3e405dcf7a22f06689ecebad36`。本记录只覆盖 `apps/backend/`，总计划与跨应用结果由 `docs/delivery/2026-11-20-m1a-device-monitoring/` 汇总；无 commit/push 或生产操作。

## 任务闭环

| 需求/计划用例 | 实现 | 自动化证据 | 结果 |
| --- | --- | --- | --- |
| A01–A03 双管理员、会话、CSRF、限速、敏感错误 | `services/auth.py`、`api/`、`settings.py`、`cli.py` | `test_auth.py`、`test_cli.py`、`test_settings.py` | 通过 |
| D01 单次短时配对/并发消费 | `services/devices.py`、`persistence/` | `test_devices.py` 配对并发/过期/摘要用例 | 通过 |
| D02 设备身份、撤销即时生效 | 同上 | `test_devices.py`、`test_concurrency.py` | 通过 |
| D03–D04 原ACK重放、旧/冲突序号、在线/占用分离 | 同上 | `test_devices.py`、`test_concurrency.py` | 通过 |
| F01 初始迁移、模型一致、降级重升、失败回滚、重启恢复 | `migrations/`、`migration.py` | `test_migrations.py`；真实约束失败而非Mock数据库 | 通过 |
| S01 本地1000台设备聚合与分页边界 | 既有总览/分页API，无生产源码修改 | `test_device_scale.py`；10→1000台、20/100条分页、SQL次数和返回行数 | 通过 |
| R01 静态、类型、发行包 | `pyproject.toml`、`uv.lock` | 下列命令及 wheel 迁移内容检查 | 通过 |

测试数据均为明确测试账号与临时 `autojobs_test_<uuid>` schema，数据库来自 root 启动的本机独立 PostgreSQL 17.12 容器。没有连接生产、数仓、业务网页或钉钉。仅 CLI 无安全终端测试替换 getpass 外部边界；核心 API、数据库、锁、事务与迁移均真实执行。

## 实际命令与结果

目录 `D:\codex\autojobs\apps\backend`，Windows开发机、CPython3.12.7、uv0.11.15。数据库URL只在当前进程中注入 `AUTOJOBS_TEST_DATABASE_URL`，不写入记录。

| 命令 | 退出码/实际结果 |
| --- | --- |
| `uv sync` | 0；44个包锁定并安装 |
| `uv run ruff check src tests` | 0；All checks passed |
| `uv run ruff format --check src tests` | 0；27个文件均已格式化（加入规模回归后的结果） |
| `uv run mypy src` | 0；19个源文件，无类型错误 |
| `uv run pytest -q` | 0；32通过、0失败、0跳过；7.09秒；1条依赖弃用警告（加入规模回归后的最终结果） |
| `uv run pytest -q -s tests/test_device_scale.py` | 0；1通过、0失败、0跳过；0.99秒；输出下述实测值 |
| `uv build` | 0；sdist和wheel生成；已检查wheel包含迁移env和0001文件 |
| `uv run autojobs-server --help` | 0；migrate/admin-create/serve入口可用 |
| `git diff --check -- .` | 0；无已跟踪差异空白错误；新增源码另由ruff检查 |

最初静态检查发现布尔推断和类型注释问题，修正后上述检查通过。开发中补充并复验：getpass无安全终端禁止回显、无效UTF-8字符串安全422、CSRF格式预校验、生产Secure默认、并发心跳原确认、撤销竞争，以及服务异常退出释放连接池。没有通过降低断言、删测或跳过测试取得通过。

### 本地规模/分页补充证据

S01计划：在每测独立schema内先合成10台设备，再补足1000台；覆盖空闲、忙碌、待核实、worker离线、未收到心跳、心跳过期和撤销。固定UTC测试时钟，在真实PostgreSQL上逐页核对20/100条结果、相同创建时间下的ID排序、重复首屏、越界空页、无重复遗漏、无令牌摘要外泄；通过SQLAlchemy `after_cursor_execute`统计每次API的SQL条数与PostgreSQL返回行数。没有Mock总览/分页逻辑、没有新依赖，也不设依赖机器负载的耗时阈值。

1000台中800台未撤销：在线600、离线200、忙碌200、需关注400，实际聚合与预期一致；两种页大小均完整遍历同一800条可见设备。认证查询包含在以下SQL条数中，不含连接池内部健康探测；聚合只返回一行，分页SELECT返回行数不超过20/100，并实际检查包含LIMIT/OFFSET。

| 合成设备数 | 总览SQL条数 / 实测毫秒 | 每页20条SQL条数 / 首屏 / 最大 / 全部请求累计毫秒 | 每页100条SQL条数 / 首屏 / 最大 / 全部请求累计毫秒 |
| --- | --- | --- | --- |
| 10 | 2 / 12.463 | 3 / 11.088 / 11.088 / 25.712（3次请求） | 3 / 7.796 / 7.796 / 21.628（3次请求） |
| 1000 | 2 / 7.411 | 3 / 9.197 / 18.277 / 389.750（42次请求） | 3 / 9.965 / 12.392 / 106.661（10次请求） |

请求次数包含所有数据页、一个越界空页和重复首屏；耗时为本机TestClient到真实PostgreSQL的整次API调用，不含造数和fixture初始化，不是公网HTTP或生产容量承诺。结论仅为：本次10/1000台样本下每个请求的SQL次数不随设备数量增长，数据库和HTTP分页响应均受页大小限制。缓存与机器负载会影响耗时，不能从单次测量推断规模越大越快。

## 依赖、风险与边界

精确依赖来源/哈希在 `uv.lock`（PyPI发布物；协议包为本仓库路径）；安装元数据核对的主要运行依赖如下：

| 依赖 | 实际版本 | 许可证 |
| --- | --- | --- |
| FastAPI | 0.165.0 | MIT |
| SQLAlchemy | 2.0.58 | MIT |
| Alembic | 1.20.1 | MIT |
| psycopg / psycopg-binary | 3.3.9 | LGPL-3.0-only |
| argon2-cffi | 25.1.0 | MIT |
| pydantic-settings | 2.16.3 | MIT |
| uvicorn | 0.54.0 | BSD-3-Clause |

- 已知非阻断P2：当前Starlette对httpx TestClient发出未来迁移到httpx2的弃用警告，测试仍实际运行通过；本轮不为消警告引入另一套测试客户端。
- 无已知未关闭P0/P1。此包没有声称容量、真实TLS、Windows10现场、生产故障恢复或外部漏洞库扫描通过；最多4个并发请求用例只验证事务规则，不是容量测试。
- 显式降级会删除本版表，仅隔离测试使用；生产发布必须具备经验证的备份恢复方案。root另外负责pg_dump/pg_restore和真实HTTP/Vue/agent闭环，结果应查看总交付报告，不能用本包重启恢复测试代替。
- 生产反向代理限流、请求接收超时、账号恢复/轮换、过期会话/审计保留和长期容量仍需后续部署方案。当前CLI默认不信任代理转发地址头；同一代理下共享登录限流窗口。

## 质量状态（工作包交付时）

Codex开发完成：是。测试计划/用例生成：是。自动化测试执行：是，32通过。人工验证：未执行。独立复核：交主agent安排，本文未宣称通过。CI：未执行。开发最终确认：未取得。人工代码评审：未执行。允许生产发布：否，仍需整体门禁。AI自检结论：有条件通过（上述非阻断警告及整体/现场验证边界）。

Codex自检通过不等于开发自测确认、人工代码评审、CI验证或发布审批通过。


## 完整平台增量验证（2026-11-20）

模式全过程开发，L3（状态、数据库、并发、执行授权和外部通知）。基准179627cfeeae6d3e405dcf7a22f06689ecebad36，保留M1A未提交变更，仅写apps/backend。用户授权继续完整开发和Win11本地试点，人工最终验收由用户承担。实现计划/接口冻结见API_CONTRACT.md及总交付计划。

| 工作包/用例 | 实现 | 自动化证据 | 结果 |
| --- | --- | --- | --- |
| B01任务版本与快照 | services/tasks.py、runs.py、operation_models.py | test_platform的字段边界、ZIP穿越、immutable版本及run快照 | 通过 |
| B02派发/授权/停止/结果 | services/dispatch.py、runs.py | 重复提交/事件、跨设备越权、同机并发领取、取消授权竞争、旧事件不倒退、空闲心跳不释放、严格success及多行兼容 | 通过 |
| B03定时与故障 | control.py、0002迁移 | 每日多时点、暂停、漏跑、排队超时、授权后离线不释放、same-time FIFO、reconciling单次告警 | 通过 |
| B04环境 | run快照和dispatch环境证据 | 900秒独立限时、prepare后run/check使用受管Python、修改配置后旧结果不覆盖、环境success ready/path类型 | 通过 |
| B05通知 | services/notifications.py | Fernet密文、无明文返回、官方URL限制、加签参数、HTTP200业务错误、3次上限、坏JSON/null/array/bool/64KiB响应、成功开关和主动停止策略 | 通过 |
| B06兼容/恢复/规模 | 0002迁移、Task列表批量查询、现有M1A | 降级重升保留账号hash/device凭据、模型迁移一致、31任务分页最多5SQL、原32项M1A回归 | 通过 |

最终实际命令（根目录）：

- `apps/backend/.venv/Scripts/ruff.exe check apps/backend/src apps/backend/tests`：退出0。
- `apps/backend/.venv/Scripts/ruff.exe format --check apps/backend/src apps/backend/tests`：退出0，38文件格式符合。
- `apps/backend/.venv/Scripts/mypy.exe --config-file apps/backend/pyproject.toml apps/backend/src`：退出0，28源模块。
- 从ignored本地数据库配置仅在当前进程设置AUTOJOBS_TEST_DATABASE_URL后，`apps/backend/.venv/Scripts/pytest.exe apps/backend/tests -q`：退出0，87通过/0失败/0跳过，39.78秒。每测试随机schema自动清理，真实PostgreSQL事务/行锁，不修改public。
- `uv build --project apps/backend`：退出0，sdist和wheel成功。
- 独立审查执行端时另运行 `apps/agent/.venv/Scripts/pytest.exe apps/agent/tests/test_remote_execution.py -q`：退出0，10通过/0.39秒。此项属于独立验证，不计入后端87项。

缺陷与复验：P1受管prepare后check错误检查基础Python、P1成功结果验证过松（包括bool冒充exit0）、P1多行message兼容、P1机器人坏JSON导致control退出均经独立审查发现并修复增测；自身回归发现相同时点UUID排序导致FIFO不稳定，改数据库identity顺序并复验。P2通知慢网络阻塞计划扫描改CLI独立线程和独立连接，新增扫描不调用通知网络验证。过程中iter_raw对已缓存测试响应报StreamConsumed造成7例失败，已改iter_bytes(1)+拒绝压缩+总时限检查并回归87全部通过；不将中间失败报告为通过。

独立AI复核由platform_agent对后端代码/用例进行，所提有效问题已修复复验；最终结论见总交付审查记录。本人反向只读复核执行端远程命令/授权/事件持久化/prepare Job监督，未发现新增可证明P0/P1，并执行其10项远程协议测试。双方均不把AI复核当人工评审。

外部边界：钉钉使用HTTPX受控transport，不向真实群发送；网络响应成功测试不证明实际机器人权限/安全关键词/签名配置有效。日志/结果需脚本先脱敏，通知再次过滤常见敏感键，不声称能自动识别任意业务隐私。通知可能因网络成功与数据库提交间崩溃而重复，不保证恰好一次；Webhook/key须一起备份，丢key需要重配。日计划仅Asia/Shanghai HH:mm，未实现任意Cron/跨时区。长日志只保留云端尾部，完整原文在执行端。无P0/P1未关闭；非阻断Starlette/TestClient弃用警告保留。真实Win11全链路、Docker和恢复演练由主agent记录，人工业务验收、真实钉钉及生产发布未验证。

质量：Codex后端开发完成=是；计划/用例生成=是；自动化执行=是；人工验证=未执行；独立AI复核=已执行并复验；CI=未执行；开发最终确认=未取得；人工评审=未执行；允许生产发布=否。AI自检=有条件通过，等待整体门禁及用户最终验收。Codex自检通过不等于开发自测确认、人工代码评审、CI验证或发布审批通过。

## 参数及定时筛选增量（2026-11-20）

本节只说明本轮后端工作包。模式全过程开发，按总计划L3，基准仍为179627cfeeae6d3e405dcf7a22f06689ecebad36。工作区既有后端大部分尚未追踪，本轮未回退、提交或部署；仅编辑任务入参/路由/服务、派发/控制、所属测试和契约。计划入口为 `docs/delivery/2026-11-20-usability-parameters/plan.md`。

| 需求/用例 | 实现 | 自动化与结果 |
| --- | --- | --- |
| U02 定时筛选 | operation_routes.py SQL条件复用于计数和数据查询 | 26项跨页all/configured/enabled/paused、空页及非法枚举，通过 |
| U03 参数边界 | TaskInput/RunInput复用共享TaskParameter；环境OperationInput不接覆盖 | 重名、相对路径、错类型、文本/项数/总大小越界及环境覆盖拒绝，通过 |
| U04 快照与幂等 | Task.configuration、Run.snapshot深复制；parameters_override保留原始请求语义 | 默认、完整覆盖、[]清空、默认不改、保存后历史不变、重放及冲突、深复制，通过 |
| U05 新旧兼容 | enqueue与dispatch版本门禁；无参数命令不新增字段 | 0.2无参可用、有参409；排队后降级失败并推进下一轮；已授权降级不释放；旧JSON读[]，通过 |
| U05 定时恢复 | control继续处理其他任务、通知兼容失败 | 同次扫描旧端失败/新端排队、不重复生成；过期仍missed，通过 |
| U07 环境报告 | 配置变化清空、按参数比较回填、环境回执先任务后设备/运行锁 | 清空旧报告、迟到回执不覆盖、回执与新运行并发完成，通过 |
| U10 后端回归 | 原认证/权限/设备/队列/环境/通知/迁移测试 | 本轮20项及原87项共107通过，无失败/跳过 |

真实证据命令（仓库根目录）：

- `apps/backend/.venv/Scripts/ruff.exe check apps/backend/src apps/backend/tests`：退出0。
- `apps/backend/.venv/Scripts/ruff.exe format --check apps/backend/src apps/backend/tests`：退出0，39文件。
- `apps/backend/.venv/Scripts/mypy.exe --config-file apps/backend/pyproject.toml apps/backend/src`：退出0，28源模块。
- 仅当前进程从被忽略的本机连接配置设置 `AUTOJOBS_TEST_DATABASE_URL`，未打印连接串；`apps/backend/.venv/Scripts/pytest.exe apps/backend/tests -q`：退出0，107通过/0失败/0跳过，47.45秒。测试独占随机schema并清理，未操作public业务数据。
- `uv lock --project apps/backend`：退出0，仅本仓库autojobs-protocol由0.1.0升0.2.0，不升级第三方依赖；wire0.1不变。
- `uv sync --project apps/backend --locked`：退出0，更新本地共享包版本并重建editable后端；安装元数据确认autojobs-protocol=0.2.0。跨盘硬链接退化为复制的非阻断提示已记录。
- `uv build --project apps/backend`：退出0，sdist和wheel成功。
- `git diff --check -- apps/backend`：退出0；由于既有文件尚未追踪，实际文件范围还通过逐文件检查及静态检查核验，不把Git输出当完整差异。

首轮静态检查发现3项导入整理和4文件格式问题，局部修正后复检通过；首次17个新增用例全部通过，补充总大小、并发与过期兼容三项后107项全回归通过。保留已有Starlette/TestClient弃用警告，不以升级第三方依赖扩大范围。测试不向真实钉钉发送消息。

兼容/回滚：无模型、schema或存量数据迁移。旧记录缺字段按[]读取，新参数可保存但旧端不能执行；回退应用前须暂停含参数的定时任务并处理排队运行，避免旧代码忽略新增快照字段。共享包和应用代码需按同一版本组合恢复。此处仅后端验证，真实脚本路径读写、Win10升级包、前端交互与全链路结果由主任务独立记录。

质量状态：Codex后端开发完成=是；测试计划/用例已生成=是；自动化已执行=是；人工验证=未执行；剩余未验证=跨端集成、现场Win10与人工验收；独立复核=等待总任务安排；CI=未执行；开发最终确认=未取得；人工代码评审=未执行；允许发布=否。当前后端自检为有条件通过，无已知未关闭P0/P1。Codex自检通过不等于开发自测确认、人工代码评审、CI验证或发布审批通过。

### 独立复核缺陷修复与最终回归

另一个独立agent发现并在真实PostgreSQL复现两项P1，均按原有层次局部修复，未改变schema和权限规则：

1. 旧客户端PUT未包含新字段parameters时默认空数组清除了任务已有参数。修正为更新时省略保留、显式[]清空；新增用例同时验证保留环境报告和清空时使报告失效。
2. 事件路由先带锁鉴权取得Device锁，使服务中的Task→Device→Run顺序实际失效；与持Task锁的入队外键检查交错，可产生SQLSTATE40P01死锁。事件鉴权移入服务：无锁初检身份/归属，环境操作先Task锁，再带锁二次鉴权并`populate_existing`刷新，随后Run锁。原有撤销校验未删除。新增确定性交错用例验证入队完成，以及等待Task期间设备被撤销时回执401且不写成功结果。

修复后实际命令：参数模块 `apps/backend/.venv/Scripts/pytest.exe apps/backend/tests/test_task_parameters.py -q` 退出0，23通过；全部后端 `apps/backend/.venv/Scripts/pytest.exe apps/backend/tests -q` 退出0，110通过/0失败/0跳过，45.17秒（仍采用上述随机schema安全环境配置）。同轮ruff check、ruff format --check（39文件）、mypy（28模块）、uv build、git diff --check再次退出0。

独立agent正在复验上述修复，最终独立结论由总任务报告登记；本节不把自己的修复后测试冒充独立复验、人工代码评审或CI。该段覆盖前段中间状态的“无已知P1”记录：两项发现有记录、已实现修复且自动化复验通过；仍需独立关闭及用户最终验收。
