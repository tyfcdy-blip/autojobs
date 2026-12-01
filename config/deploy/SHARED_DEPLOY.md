# 复用现有服务：部署到 https://ai.muyaju.net/autojobs/

**已有生产实例升级请先阅读同目录 `UPGRADE.md`，使用 `upgrade.sh`。本文下面的 `install` 仅适用于全新安装，不能用于覆盖既有实例。**

用户已确认使用现有域名的 `/autojobs/` 路径，并选择全新安装。只部署 AutoJobs API 与 control 两个常驻容器；`migrate` 是按需运行的工具。现有 Nginx 托管前端并转发 AutoJobs 路径，现有 PostgreSQL 实例中新建独立数据库和专用账号。现有本机账号、任务和运行历史不迁入云端。

本说明和模板不会自行访问服务器、建库、迁移或开启计划。本地测试范围以交付记录为准，不代表服务器已部署或已通过人工验收。

## 使用安装脚本

带安装脚本的服务器包提供 `install.sh`。要求：Linux x86_64、root、本机 `/var/run/docker.sock`、Docker Compose，以及 **Python 3.9 或以上版本**。只使用 Python 标准库，无需 pip；不自动安装或升级系统软件。运行前核对同级 SHA256 清单并解压到独立新目录，保留发布包。不要把新版包覆盖到已经安装的目录。

**CentOS 7 / Python 3.6 宿主：** 将补充的 `install-container.sh`、`install_container.py` 放在原包目录，后续把本说明中的 `bash install.sh` 换为 `bash install-container.sh`。引导仅用 Python 3.6 标准库，真正安装器运行在已交付镜像的 Python 3.12 内；不升级系统 Python、不拉取新镜像。先校验原包，然后导入本地镜像、检查宿主 Docker CLI/Compose 在临时容器内可运行，再执行原安装器。此方式的 `check` **会导入镜像并运行临时检查容器**，不建库、不修改 Nginx、不启动 AutoJobs 服务；与下述直接入口的只读检查有所区别。

临时安装容器以 root 运行，使用本机 Docker socket；socket 具备 Docker 管理能力。仅挂载包目录和 Nginx 配置/网页目录为可写，Docker CLI、Compose 插件及可选 `SSL_CERT_FILE` 公共 CA 为只读文件；不挂载整个宿主根目录，不使用 privileged，不修改既有目录的 SELinux 标签。Nginx 两个目录必须位于已确认的 `/mnt/docker/basic/nginx` 内，且不能相互包含或覆盖安装包；其他隔离环境须显式提供 `--nginx-root`。保留密码输入终端，结束后自动移除临时容器。原站点需使用目录 bind 挂载，宿主 CLI/插件不兼容时会在安装前停止。补丁不覆盖原包负载或 `manifest.json`，旧包校验仍然有效。原安装器结束时可能仍显示旧命令提示，此宿主请始终使用 `install-container.sh`。

在解压后的包目录中，先执行只读检查：

```bash
bash install.sh check
```

检查包文件、Docker、本机网络、Nginx 挂载与唯一 HTTPS 站点、数据库名称占用。此命令不导入镜像、不建库、不修改站点、不启动应用。若当前数据库管理连接要求密码，`check` 可能因未提供密码停止；`install` 会隐藏询问管理员密码。也可用 `--database-admin 用户名` 指定管理账号，不在命令里填写密码。

正式执行安装：

```bash
bash install.sh install
```

脚本自动导入并核验镜像，生成独立数据库密码和通知密钥，准备专用 `autojobs` 库与普通角色，运行显式迁移，部署静态网页、启动 API，并只在原 HTTPS server 内添加 AutoJobs include。新库和角色带本次安装归属标记；同名未知对象会拒绝接管。

安装时分别为 **admin_one**、**admin_two** 隐藏输入密码两次，密码长度为 12–128 字符。没有默认密码，密码不需要发到聊天。重跑同目录的安装会保留已有账号和密码。脚本不会在安装结束时启动调度。

访问 `https://ai.muyaju.net/autojobs/`，确认登录与原有项目正常后执行：

```bash
bash install.sh start
bash install.sh status
```

`start` 先核对本次环境配置、资源归属、数据库身份和公网 HTTPS 页面/API，再启动 control；不会跳过证书验证。`status` 显示安装阶段和本项目容器状态。默认容器、网络和域名已按本服务器设置，另有命令行参数供其他隔离环境使用，见 `bash install.sh --help`。

### 失败、重跑与回退

- 安装状态及 Nginx 原配置备份保存在包目录 `.autojobs-install/`（700），状态与 `.env.shared` 为 600。它们包含数据库密码/通知密钥，是恢复依据，必须保留并单独备份，不要上传聊天或提交 Git。
- 同目录重跑 `install` 可继续已完成的安全阶段。环境文件、发布包、挂载归属或站点被修改时会停止；不要通过删状态文件强行重装。
- Nginx 接入先备份，写入前复查原文，`nginx -t` 成功才 reload。检测或重载失败时恢复本次配置；若发现其他人的后续修改则拒绝覆盖，并保留现场供人工合并。仅支持目标文件处在目录 bind 挂载内，单文件挂载及无法可靠解析的站点需要使用下方手工流程。
- PostgreSQL 的 `CREATE DATABASE` 不能与 COMMENT 放进同一事务。极少数情况下若正好在两步之间中断，脚本保留新库并拒绝自动认领。由管理员根据状态中的安装标识、库是否为空及所有者核查恢复标记；不自动删除数据库重试。
- `rollback` 用于撤回本次接入，不是数据库降级：

```bash
bash install.sh rollback
```

脚本要求没有启用的定时、排队或活动运行，再停止本项目服务并撤回 Nginx include。停止入口后会再次检查竞态，拒绝时恢复原服务运行状态。若恢复服务也失败，会明确报错。新库、账号、静态发布目录、密钥与备份均保留；不会删除共享数据库卷或其他项目网络。回退后可在同目录重新运行 `install` 恢复入口。

这些自动化检查不能替代实际业务结果、原有项目全部路径和真实钉钉送达验收。服务器现场安装、Compose 2.27.1 同版本验证和人工专项评审仍需完成。下方保留分步操作说明，用于了解每步行为和处理不受脚本支持的现场配置。

## 服务器与路径

| 项目 | 已知配置 |
| --- | --- |
| 架构 / Compose | Linux x86_64 / Docker Compose v2.27.1 |
| 对外地址 | `https://ai.muyaju.net/autojobs/` |
| AutoJobs 部署目录 | `/mnt/docker/muyaju/autojobs/`，独立于既有总 Compose |
| Nginx 容器 / 版本 | `nginx` / 1.31.1 |
| Nginx 网络 | `basic_basic_net` |
| 配置挂载 | `/mnt/docker/basic/nginx/conf.d` → `/etc/nginx/conf.d` |
| 网页挂载 | `/mnt/docker/basic/nginx/html` → `/etc/nginx/html` |
| 证书挂载 | `/mnt/docker/basic/nginx/cert` → `/etc/nginx/cert`，沿用现有 HTTPS 站点 |
| PostgreSQL 容器 / 版本 | `muyaju-data-reservoir-db-1` / 17.11 |
| PostgreSQL 网络 | `muyaju-data-reservoir_database` |

实际数据库镜像是定制镜像；官方 PostgreSQL 17.11 的隔离验证只能覆盖应用 SQL/驱动与部署链路，不能替代对现有实例权限、扩展、配置、负载和备份的检查。

## 网络及同域名边界

- API 加入现有代理和数据库两个 external 网络，使用专用服务名 `autojobs-api`；migrate 只加入数据库网络。control 加入数据库网络及本项目管理的普通 bridge 网络 `notification_egress`。Compose 不声明 PostgreSQL/Nginx 服务、不映射宿主端口、不声明数据卷，不管理现有 external 网络生命周期。
- 加入现有网络前确认没有其他容器使用 `autojobs-api` 名称或别名。此固定别名仅部署一套 AutoJobs；第二套环境需独立网络与别名。
- control 的钉钉发送需要出站 HTTPS。专用 `notification_egress` 网络只连接 control，不连接 API、PostgreSQL 或 Nginx；即使数据库网络是 `internal=true`，也能通过这个普通 bridge 网络建立出站路由，无须改变原网络。服务器防火墙、域名解析与钉钉实际可达性仍须联调，不能用“任务已执行”代替“钉钉已送达”。停止/移除本项目时，Compose 只管理自己创建的此网络，两个 external 网络仍由原项目管理，不能删除。
- 浏览器和执行端使用 `https://ai.muyaju.net/autojobs/`。Nginx 将 `/autojobs/api/...` 去掉部署前缀后转发为 `/api/...`；后端接口路径保持原协议。
- `AUTOJOBS_ALLOWED_ORIGINS` 仍是 `["https://ai.muyaju.net"]`，不能包含 `/autojobs/`，因为浏览器 Origin 只包含协议、主机和端口。
- Nginx 将登录和退出响应的 Cookie Path 从 `/` 改为 `/autojobs/`。其他同域名应用及 `/api/` 根路径不由 AutoJobs 片段接管。
- `/autojobs` 跳转到 `/autojobs/`。`^~` 前缀 location 限定处理范围，避免现有全局静态资源正则截获 AutoJobs 的资源。上线前仍须确认没有其他项目占用 `/autojobs/`。

## 部署包与配置

将部署包存入 `/mnt/docker/muyaju/autojobs/` 下的独立发布目录。下文在解压后的包根目录运行，包含 `server-image.tar`、`frontend/`、`compose.shared.yml`、`.env.shared.example`、`nginx.shared.conf.template` 和本说明。镜像标签与完整文件名以随包清单为准。

1. 通过随包 SHA-256 清单核对文件，保存发布包和清单。执行 `docker load -i server-image.tar` 导入镜像；此操作不启动应用。`.env.shared` 中填写该包实际导入的镜像标签，不使用未核验的同名旧镜像。
2. 复制 `.env.shared.example` 为 `.env.shared`，权限设为 `600`。填写镜像标签、两个现有网络、专用数据库连接串和独立通知密钥。不要把真实配置、密码或通知密钥发到聊天或日志。
3. 数据库连接串结构为 `postgresql+psycopg://autojobs:URL_ENCODED_PASSWORD@muyaju-data-reservoir-db-1:5432/autojobs`。密码须 URL 编码，容器内不能用 `localhost` 指代既有 PostgreSQL。API/control 的 Secure Cookie 强制开启。
4. 新库使用新生成的通知密钥：随机 32 字节经 URL-safe Base64 编码。API/control 使用同一值，备份时单独保存，不使用测试配置中的值。
5. `frontend/` 必须是以 `/autojobs/` 为 base 构建的这次产物，不使用以前根路径构建的网页。将它放到宿主独立目录 `/mnt/docker/basic/nginx/html/autojobs/releases/<发布标识>/`，保留其他项目目录和旧 AutoJobs 发布目录。
6. 将模板唯一占位符 `__AUTOJOBS_HTML_ROOT__` 替换为对应的 **Nginx 容器内**目录 `/etc/nginx/html/autojobs/releases/<发布标识>`。只替换这个标记，保留 `$1`、`$uri`、`$http_host` 和 `$autojobs_backend`，不要对整个文件执行无限制 `envsubst`。

`<发布标识>` 是待填写的版本名，不是直接执行的命令。生产配置及证书不包含在部署包里；源码模板位于 `config/deploy/`。

## 全新独立数据库准备

本步骤由服务器管理员在现有 PostgreSQL 的受控管理入口执行，只操作新的 `autojobs` 库与角色。先确认同名库和角色都不存在；若存在，停止并核实归属，不能直接覆盖或复用。

在交互 `psql` 中先执行：

```sql
\set ON_ERROR_STOP on
SELECT datname FROM pg_database WHERE datname = 'autojobs';
SELECT rolname FROM pg_roles WHERE rolname = 'autojobs';
```

两项查询均为空并确认名称可用后，再逐步执行：

```sql
CREATE ROLE autojobs LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION;
\password autojobs
CREATE DATABASE autojobs OWNER autojobs;
REVOKE ALL ON DATABASE autojobs FROM PUBLIC;
```

`\password` 隐藏输入，避免密码写入 SQL 命令历史。专用账号具备本库迁移所需权限，不授予超级用户、建库或建角色权限；项目使用新库的 `public` schema。其他项目的数据库、角色和权限保持原配置。核实实际连接身份与数据库名称后，才可执行 AutoJobs 迁移。

## 分阶段启动与接入已有 Nginx

### 1. 校验配置、建表并启动 API

先确认外部网络、专用角色与空库、镜像和静态文件已准备好。只使用本项目的 `compose.shared.yml`，不要合并默认 `compose.platform.yml` 或修改服务器既有总 Compose。

```bash
docker compose --env-file .env.shared -f compose.shared.yml config --quiet
docker compose --env-file .env.shared -f compose.shared.yml run --rm migrate
docker compose --env-file .env.shared -f compose.shared.yml run --rm autojobs-api autojobs-server admin-create --username admin_one
docker compose --env-file .env.shared -f compose.shared.yml run --rm autojobs-api autojobs-server admin-create --username admin_two
docker compose --env-file .env.shared -f compose.shared.yml up -d autojobs-api
```

`config --quiet` 不输出展开后的秘密；不要将完整 `docker compose config` 输出发到聊天。两个管理员分别设置隐藏输入的密码。此阶段不启动 control，也未建立业务定时。

### 2. 仅在已有 HTTPS server 内加入 AutoJobs 片段

`nginx.shared.conf.template` 是 **location 片段，不含 server 块**。保存填写后的片段为宿主 `/mnt/docker/basic/nginx/conf.d/autojobs.locations.inc`，并核实现有顶层配置只自动载入 `*.conf`、不会把 `.inc` 当作顶层配置。若当前 include 规则也匹配 `.inc`，先改为不会被顶层自动匹配的独立片段位置并同步修正下方路径，不要直接放置造成现有 Nginx 配置无法加载。

备份现有站点配置，定位 `ai.muyaju.net` 对应的 **HTTPS server**（以服务器实际配置为准，如 `muyaju.conf`），仅在该 server 的花括号内部增加一次：

```nginx
include /etc/nginx/conf.d/autojobs.locations.inc;
```

不要新增重复的 `server_name ai.muyaju.net`，不要把 location 片段直接保存为被顶层自动加载的 `.conf`，不要替换现有证书、server 根目录或其他业务 location。已有 HTTPS server 的具体配置仍需服务器检查；仅凭目录挂载信息不能判定插入位置已经确认。

确认片段没有未替换标记，执行：

```bash
docker exec nginx nginx -t
```

仅语法检查成功时，执行 `docker exec nginx nginx -s reload`。失败时恢复本次添加前的站点配置并移出本次新增片段，再复查；不要通过重启全部项目试错。模板采用 Docker DNS 动态解析，配置检查不依赖 API 此刻在线，实际请求仍需 API 健康。

### 3. 网页和既有项目回归后启动 control

访问 `https://ai.muyaju.net/autojobs/`，检查网页和带前缀的静态资源正常、管理员登录/退出、任务/设备/运行/通知查询，以及其他既有项目的页面和接口。确认会话 Cookie Path 为 `/autojobs/`，退出使用相同路径清除 Cookie。

检查通过后启动控制进程：

```bash
docker compose --env-file .env.shared -f compose.shared.yml up -d autojobs-control
docker compose --env-file .env.shared -f compose.shared.yml ps
```

最后使用支持此部署前缀的新执行端包，连接 `https://ai.muyaju.net/autojobs/`。先让一台电脑重新配对并跑隔离样例，检查心跳、命令领取、参数、结果及钉钉通知，再建立实际业务定时。新云库没有原本机的配对身份，不能把局域网连接包当作已完成云端配对。

## 验收、备份和回退

逐项记录：前缀网页与静态资源、两个管理员登录/退出及 Cookie Path、带查询参数的 API 请求、现有站点回归、API 容器重建后的 DNS 恢复、PostgreSQL 身份与库名、设备心跳、隔离脚本的参数与结果、停止/超时、真实钉钉群送达。登录成功不能代表完整链路通过。

备份以 AutoJobs 独立数据库为单位，另存通知密钥、后端镜像、前端版本、片段/站点配置和环境配置；执行端保留配对状态与 SQLite 账本。共享 PostgreSQL 数据目录属于其他业务，不能通过覆盖或删除整个卷回退 AutoJobs。

应用回退前先暂停后续定时、处理排队和活动轮次，停止 AutoJobs control 并核对执行电脑。停止调度不代表正在执行的脚本已经停止。保留所有记录后，选择数据库结构兼容的旧后端和匹配的 `/autojobs/` 前端版本，片段 alias 指回对应目录，仍须 `nginx -t` 成功再 reload。

本轮首次部署没有默认可用的旧云端版本。可停止两个 AutoJobs 应用容器、撤下本次 server 内 include，保留新库和证据待处理；已有项目照常使用原配置。不要在共享实例执行破坏性 downgrade，也不要恢复旧库后直接开启计划，避免业务重复执行。需要恢复数据时，先制定并验证独立库恢复及执行端账本对齐方案。

若以后改为迁移本机历史数据，须单独处理停止调度、备份验证、通知密钥、设备地址/凭据和运行账本一致性，不能把本次新库流程当作迁移流程。

## 配置依据与验证边界

- [Docker Compose external 网络](https://docs.docker.com/reference/compose-file/networks/#external)：引用已存在的网络，生命周期由原项目管理。
- [Nginx proxy_pass](https://nginx.org/en/docs/http/ngx_http_proxy_module.html#proxy_pass)、[resolver](https://nginx.org/en/docs/http/ngx_http_core_module.html#resolver) 与 [proxy_cookie_path](https://nginx.org/en/docs/http/ngx_http_proxy_module.html#proxy_cookie_path)：去掉前缀后的请求转发、运行时 DNS 与 Cookie 路径改写。
- 项目实际配置入口为 `apps/backend/src/autojobs/settings.py`，数据库访问为 `persistence/database.py`；迁移仅由显式 CLI 调用。实际测试结果以本轮交付记录为准。

Codex 自检通过不等于开发自测确认、人工代码评审、CI 验证或发布审批通过。
