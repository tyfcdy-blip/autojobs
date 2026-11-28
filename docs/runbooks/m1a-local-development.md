# M1A 本地联调

本阶段能登录中台、配对电脑、查看在线/占用状态、撤销连接；暂不支持网页上传或运行脚本。现有任务仍从执行端本地入口提交。需要 Python 3.12、uv、Node 24.15+（24.x）、pnpm 11.9、Docker，以及运行执行端的 Windows。

## 准备与启动

1. 按 [开发数据库说明](../../config/deploy/README.md) 设置随机密码并启动 PostgreSQL，确认容器 healthy。
2. 按 [后端 README](../../apps/backend/README.md) 安装依赖、设置数据库/来源/Cookie 环境变量，显式运行 `autojobs-server migrate`。分别交互创建两个独立管理员账号，不把密码放命令行或文档。
3. 在一个终端启动后端：`uv run --project apps/backend --frozen autojobs-server serve`，默认 `127.0.0.1:8000`。
4. 在另一个终端安装并启动网页：`pnpm --dir apps/frontend install --frozen-lockfile`，然后 `pnpm --dir apps/frontend dev --port 5173 --strictPort`。打开 `http://127.0.0.1:5173`，登录已创建的账号。
5. 在“执行电脑”生成配对码，按 [执行端 README](../../apps/agent/README.md) 的 `pair --server-url http://127.0.0.1:8000` 命令交互输入，然后启动同一状态目录的 `serve`。配对时先停止 worker；状态目录不能已有注册。

上面命令中的 `uv --project` 不会自动读取 `.env`。后端配置需要由当前进程环境提供。不要把生产 Webhook、账号、浏览器会话或业务数据用于联调。

## 判断是否正常

电脑配对但 worker 未启动时，不能显示“空闲”。常驻执行端启动并首次有效上报后显示在线/空闲；提交本地隔离任务后显示忙碌；任务结束后恢复空闲。任务结果继续保存在本机，网页只显示活动摘要。

断开执行端或停止常驻程序后，经过配置的失联阈值显示离线/待确认，不自动清除最后活动。停止 API 时执行端继续监管本地任务，API 恢复后重新上报。网页只关闭浏览器标签页不会停止执行端。

撤销电脑连接需要确认。操作只作废中台凭据，不停止本地程序。第一版不覆盖旧凭据重新配对；先保留旧状态目录作诊断并核对本地任务，再按执行端说明准备新状态目录。已消费但未成功保存的配对码需要在中台撤销该记录后重新生成。

## 可重复真实端到端

测试只允许本机 PostgreSQL、随机临时 schema、合成账号/任务。先安装上述三个应用依赖。创建被忽略的 `data/tmp/m1a-database-config.json`，内容为 `{"url":"本地 PostgreSQL psycopg 连接串"}`；也可通过 `AUTOJOBS_E2E_DATABASE_CONFIG` 指向自己的本地配置文件。不要在日志输出该文件。

```powershell
pnpm --dir apps/frontend exec playwright install chromium
pnpm --dir apps/frontend test:e2e
uv run --project apps/backend --frozen pytest tests/integration/test_m1a_backup.py -q
```

也可使用已安装的 Chrome 或 Edge，避免另下载测试浏览器；仅对当前终端设置 `AUTOJOBS_E2E_BROWSER_CHANNEL=chrome` 或 `msedge` 后运行 `test:e2e`。测试会新建隔离浏览器上下文，不读取个人浏览器资料目录。

浏览器测试会启动自己的 API（8000）、网页（5173）和真实执行端，不能与另一份 worker/这些端口上的开发服务同时运行。测试结束清理自己创建的进程、临时 schema 和状态目录；不接管已有服务。截图只保留合成信息，登录密码和配对码不进入截图/追踪。备份测试要求本仓库 Compose 的容器名、数据库名和54329端口，防止误操作其他数据库。

若联调异常，不要反复启动第二个 worker 或删除账本。先查看本机状态和后端安全错误，保留证据；数据库不兼容、凭据损坏或未知占用应停止扩大操作。真实 Win10 和云端生产验证仍需单独安排。
