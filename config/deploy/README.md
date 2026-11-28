# 本机 PostgreSQL 开发环境

已有 Docker Nginx/PostgreSQL 的服务器使用 [复用部署说明](SHARED_DEPLOY.md) 和 `compose.shared.yml`；该模式仅启动 AutoJobs API/control，并在现有 HTTPS 站点内为 `/autojobs/` 添加独立 location 片段。

新版离线包附 `install.sh`：`check` 只读检查，`install` 准备独立库、管理员和网页，`start` 开启调度，`status` 查状态，`rollback` 撤回本次接入并保留数据。需Linux root、Python3.9+及本机Docker；用法和恢复边界见上面的复用部署说明。实际验证见 [安装器交付记录](../../docs/delivery/2026-11-23-server-installer/report.json)。

## 完整 Linux 容器包

`compose.platform.yml` 提供 API/control/PostgreSQL/网页代理；开发机数据库仍使用原 `compose.dev.yml`，两者数据卷隔离。复制 `.env.platform.example` 为被忽略的 `.env.platform`，填写随机数据库密码、实际来源、独立 Fernet 通知密钥。连接串密码必须 URL 编码；云端来源必须 HTTPS，Secure Cookie 保持 true。网关只发布本机8080端口，生产需外层 HTTPS 入口，没有默认管理员。

在根目录执行；首次新库与已有库升级必须区分，升级前停止派发、核对运行并备份：

```powershell
docker compose --env-file config/deploy/.env.platform -f config/deploy/compose.platform.yml config --quiet
docker compose --env-file config/deploy/.env.platform -f config/deploy/compose.platform.yml build
docker compose --env-file config/deploy/.env.platform -f config/deploy/compose.platform.yml up -d --wait postgres
docker compose --env-file config/deploy/.env.platform -f config/deploy/compose.platform.yml run --rm migrate
docker compose --env-file config/deploy/.env.platform -f config/deploy/compose.platform.yml run --rm api autojobs-server admin-create --username your_admin
docker compose --env-file config/deploy/.env.platform -f config/deploy/compose.platform.yml up -d api control gateway
```

创建账号时在交互终端隐藏输入密码；禁止将密码追加到命令。迁移不随API启动执行。任务包与版本、结果同库存储，备份也需保留通知加密密钥。API/control使用非root用户、只读根文件系统，数据库不映射宿主端口。没有自动发布云服务器或配置生产证书。

本机Linux容器冒烟（先构建两个镜像）：

```powershell
$env:PYTHONUTF8 = '1'
uv run --project apps/backend --frozen python tests/integration/verify_container_stack.py
```

验证器使用18080端口和随机Compose项目，新建数据库、运行迁移并验证真实登录/查询/网页代理；只清理本次测试项目及卷。实际结果见 [交付报告](../../docs/delivery/2026-11-20-platform-completion/report.md)。构建采用 [uv官方容器说明](https://docs.astral.sh/uv/guides/integration/docker/) 的锁定依赖和非editable安装。uv固定0.11.15，Python固定3.12系列、Node固定24系列、nginx稳定系列；系列镜像标签未来可更新，每次发布需重新验证。

## 原有本机开发数据库

`compose.dev.yml` 仅运行开发数据库，不部署生产中台。PostgreSQL 17.12 只监听 `127.0.0.1:54329`，项目名 `autojobs-m1a-local`，使用独立持久卷。第一次启动前复制 `.env.example` 为同目录 `.env`，填写自己生成的随机数据库密码。`.env` 已被 Git 忽略，无默认密码，不要提交或把完整配置输出到日志。

在仓库根目录执行：

```powershell
docker compose --env-file config/deploy/.env -f config/deploy/compose.dev.yml config --quiet
docker compose --env-file config/deploy/.env -f config/deploy/compose.dev.yml up -d
docker compose --env-file config/deploy/.env -f config/deploy/compose.dev.yml ps
```

后端通过进程环境读取 `AUTOJOBS_DATABASE_URL`，格式为 `postgresql+psycopg://autojobs_local:<本地密码>@127.0.0.1:54329/autojobs_dev`。密码含 URL 特殊字符时必须编码；随机 URL-safe 密码可避免这类转义。详细建表、建账号和运行步骤见 [后端说明](../../apps/backend/README.md)。本地 HTTP 开发必须显式设置 `AUTOJOBS_SECURE_COOKIES=false`；生产保持 Secure 并配置 HTTPS 来源。

停止本轮开发数据库但保留数据：

```powershell
docker compose --env-file config/deploy/.env -f config/deploy/compose.dev.yml stop
```

不要给 `down` 加 `--volumes`，这会删除本地数据。修改数据库密码配置不会自动修改已有卷内账号密码；不能靠反复启动完成密码轮换。测试使用独立随机 schema，测试清理只删除本次创建的 schema。

实际拉取镜像摘要 `postgres@sha256:837bed18782820fe967067cb5328b02b0d9992c1be9a37ee0c9c492cfc03af3b`（2026-11-20，linux/amd64 本地 Docker）。来源为 [PostgreSQL 官方镜像](https://hub.docker.com/_/postgres)，版本说明见 [PostgreSQL 17 文档](https://www.postgresql.org/docs/17/index.html)。Compose 固定补丁版本；镜像来源、上线加固与生产备份属于后续部署门禁。
