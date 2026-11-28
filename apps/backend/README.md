# AutoJobs 中台 API（M1A）

本轮实现两个独立管理员账号、Cookie 登录/退出、一次性设备配对/撤销、设备心跳、在线/占用查询。Python 3.12、FastAPI、SQLAlchemy 2、PostgreSQL、Alembic；协议复用 `packages/protocol`。没有默认账号，不在服务启动时自动建表。

尚未实现脚本上传/分发、云端定时、远程启动/停止、云端业务结果账本或钉钉通知。设备心跳只表示连接与本地 worker 状态，不能证明任务业务成功。

## 安装和启动

在仓库根目录执行 `cd apps/backend`，然后：

```text
uv sync --locked
uv run autojobs-server migrate
uv run autojobs-server admin-create --username admin_one
uv run autojobs-server admin-create --username admin_two
uv run autojobs-server serve --host 127.0.0.1 --port 8000
```

先通过当前进程环境或部署配置设置下面变量；CLI 不自动加载 `.env` 文件。创建管理员必须在可隐藏密码输入的交互终端进行，密码长度12–128字符；不接受密码命令行参数。两个账号均为 admin。账号用户名3–32字符、小写字母开头，后续允许小写字母、数字、下划线、点和短横线。

| 环境变量 | 默认/要求 |
| --- | --- |
| `AUTOJOBS_DATABASE_URL` | 必填，`postgresql+psycopg://...`；通过秘密配置注入，不提交真实连接串 |
| `AUTOJOBS_DATABASE_SCHEMA` | `public`；仅小写字母、数字和下划线，小写字母开头，最长63字符 |
| `AUTOJOBS_ALLOWED_ORIGINS` | JSON数组；本机默认 `http://127.0.0.1:5173` 和 `http://localhost:5173`；部署必须配置实际 HTTPS 来源 |
| `AUTOJOBS_SECURE_COOKIES` | `true`；本机 HTTP 开发显式设 `false`，只允许 loopback 来源 |
| `AUTOJOBS_HEARTBEAT_INTERVAL_SECONDS` | `15`，范围1–300 |
| `AUTOJOBS_OFFLINE_AFTER_SECONDS` | `60`，范围2–3600且大于心跳间隔 |
| `AUTOJOBS_SESSION_SECONDS` | `43200`，范围60–86400 |
| `AUTOJOBS_PAIRING_SECONDS` | `600`，范围1–3600 |
| `AUTOJOBS_LOGIN_LIMIT` | 每个直接客户端地址每窗口 `10` 次，范围1–100 |
| `AUTOJOBS_LOGIN_WINDOW_SECONDS` | `60`，范围1–3600 |

新建专用 PostgreSQL 数据库后显式执行迁移。自定义 schema 需要预先创建，应用不会创建 schema。默认使用已存在的 `public`。不要把 M0 的 SQLite 数据库或生产数据库连接用于本轮测试。

前端通过同源代理访问 `/api`，不启用跨域通配。CLI 不信任转发地址头，反向代理后的请求共享代理地址限流；生产网关/真实客户端限流仍需部署评审。服务默认关闭自动接口文档和访问日志，必要操作有数据库审计事件；数据库错误日志只有异常类别，不记录连接串、SQL参数、Cookie或配对秘密。

## 状态和事务约定

- 登录密码使用 Argon2id。随机会话、设备令牌和配对码只存 SHA-256；浏览器 Cookie 使用 HttpOnly、SameSite=Lax、默认 Secure。写请求检查 Origin/JSON，已登录写请求同时检查会话派生 CSRF。
- 配对码消费、设备创建在同一个 PostgreSQL 行锁事务内；最多成功一次。撤销与心跳锁同一设备行，撤销完成后设备请求均返回401。
- 注册不等于在线。新序号心跳更新服务器接收时间；完全重复的序号/内容返回原 ACK，不能延长在线时间；旧序号或同号不同内容返回409。
- 失联或 worker 离线显示 unknown，保留最近活动记录。只有 worker 在线且明确报告无活动才清空。reconciling、失联和 worker 离线计入总览需关注数，正常 busy 不计入。
- 请求体最多64KiB；数据库连接5秒、语句10秒、锁等待5秒。生产请求接收超时、入口流量限制、TLS、审计保留与长期容量需部署阶段验证。

接口定义见仓库 `docs/architecture/m1a-api-contract.md`。应用工厂是 `autojobs.main.create_app(settings, clock=...)`，可注入 UTC 时钟进行时间边界测试。

## 测试与构建

在隔离 PostgreSQL 测试库设置 `AUTOJOBS_TEST_DATABASE_URL`，测试自动建立并清理 `autojobs_test_<uuid>` schema；需要建/删 schema 权限。未提供数据库时数据库测试会明确跳过，不能据此宣称集成通过。

```text
uv run ruff check src tests
uv run ruff format --check src tests
uv run mypy src
uv run pytest -q
uv build
```

覆盖真实 API、两个管理员、密码/令牌摘要、会话轮换/过期、Origin/CSRF、有限登录尝试、并发配对/心跳/撤销、非法输入与回放、失联活动保留、数据库约束故障回滚、迁移一致性/降级重升、应用重启恢复。测试不调用生产系统，也不以 SQLite 替代 PostgreSQL。只有 CLI 无安全终端测试替换 getpass 边界。

首版 Alembic downgrade 会删除本版表及其数据，只能用于隔离测试或有已验证完整备份的回退方案。生产优先保留数据库并回退应用；备份/恢复和生产迁移需要单独评审，不允许把开发测试当生产恢复证明。

依赖精确版本、来源与哈希登记在 `uv.lock`；后端 wheel 包含迁移。`autojobs-protocol` 是本仓库可编辑依赖，安装需保留相应目录或另构建协议包。


## 完整平台增量（2026-11-20）

新增任务/不可变脚本版本、手动执行/取消/停止、每日多时点定时、同机FIFO队列、结果和日志、环境检查/独立准备指令、钉钉机器人维护及发送记录。接口见 [API_CONTRACT.md](API_CONTRACT.md)。数据库新增显式迁移 `0002_platform`；旧账号/设备不变，脚本包以 BYTEA 与版本同事务存储并参与 PostgreSQL 备份，单包最大20MiB/解压100MiB/1000文件。运行列表与详情使用同一真实账本，任务更新不更改在途快照。

API以外必须启动同代码库控制进程：`uv run autojobs-server control`；`--once` 用于单次扫描诊断。主循环扫描每日 Asia/Shanghai HH:mm 时间并记录漏跑/排队超时/失联；CLI内独立通知线程使用独立数据库连接投递，外部网络不阻塞计划扫描。API进程不启动线程。数据库行锁、计划唯一键、运行创建序号和同机活动唯一索引限制重复与乱序。启动授权30秒；授权后失联保留占用，绝不直接重跑。进程实际停止以执行端证据为准。

机器人配置需在 API/control 进程设置同一 `AUTOJOBS_NOTIFICATION_KEY`（Fernet密钥）。只接受钉钉官方 HTTPS Webhook，密钥/URL以Fernet密文入库；API不返回明文，密钥丢失后需要重新配置机器人。消息固定包含AutoJobs，可用于机器人关键词安全设置；支持可选加签。HTTP200仍检查errcode，最多3次，发送失败有记录；每次网络读8秒、正文最多64KiB且总读取16秒检查（最坏仍可能等待当前一次读超时），不跟随重定向。网络已送达但数据库提交前崩溃可能重复告警，不承诺渠道恰好一次。成功通知默认关闭，环境成功与主动取消/停止不发送群告警。

准备指令默认900秒独立限时（`AUTOJOBS_ENVIRONMENT_TIMEOUT_SECONDS`），执行端新建版本环境后复检；后续运行和检查复用成功的受管解释器，准备失败保留旧环境。这里只编排环境操作，真实创建/安装由Windows执行端负责。

新增依赖已锁：cryptography47.0.0（Apache-2.0 OR BSD-3-Clause）、运行依赖httpx0.28.1（BSD-3-Clause）、协议依赖packaging26.3（Apache-2.0 OR BSD-2-Clause）。许可证来自实际已安装包元数据；不等于外部漏洞扫描。

此版代码具备本地试点功能，不代表已通过真实钉钉群、生产TLS、云端发布或人工业务验收。downgrade到0001会删除新增任务/结果/通知表，应仅在隔离验证中使用；正式回退先停control与执行端并保存完整数据库/本机账本，再恢复匹配版本，禁止直接恢复旧库并启用计划。
