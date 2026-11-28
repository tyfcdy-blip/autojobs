# 测试组织

完整平台当前测试入口见 [运行与验收手册](../docs/runbooks/platform-local-acceptance.md) 和 [本轮报告](../docs/delivery/2026-11-20-platform-completion/report.md)。`integration/platform_fixture.py`为真实Win11跨链路夹具；`verify_container_stack.py`验证本机构建的Linux容器，创建并清理独占测试项目；不会操作开发数据库卷。

当前 `unit/test_project_tools.py` 使用标准库 unittest，包含配置单元测试和通过独立进程执行工具的集成检查，统一入口为：

```text
python -m unittest discover -s tests/unit -v
```

用例在临时目录创建最小输入副本，不读取真实 `.env` 或业务数据；测试结束清理临时目录。工具测试不代表业务系统存在或通过验证。

应用内部测试遵循各应用 README。根 `integration/` 提供真实 M1A 服务/执行端夹具及 PostgreSQL 备份恢复测试；浏览器端到端测试位于 `apps/frontend/e2e/`，复用该应用 Playwright 依赖，不在根目录另建 Node 工程。运行前置条件和清理范围见 [M1A 本地手册](../docs/runbooks/m1a-local-development.md)。模板检查通过不代表上述业务验证通过；实际结果见对应交付记录。完整规范见 `docs/standards/testing.md`。

## 共享服务器部署验证

旧 Python 宿主引导新增 `test_install_container.py`；真实验证在以下原验证器命令后加 `--container-bootstrap`，使用 `python:3.6.15-slim-buster` 作为隔离宿主，通过已交付镜像的 Python 3.12 运行原安装主体。复用安装/重复/并发锁/HTTPS/回退/重装场景，额外检查非 root 属主配置权限。直接入口的 Nginx 错误注入仍由原模式验证，不把它计入容器引导模式结果。此验证不代表 CentOS 7 内核和 SELinux 已通过现场验收。

服务器安装器的纯逻辑与故障用例：`apps/backend/.venv/Scripts/python.exe -m pytest tests/integration/test_install_server.py tests/integration/test_install_database.py tests/integration/test_install_nginx.py tests/integration/test_server_bundle.py -q`。Linux真实安装验证器为 `tests/integration/verify_server_installer.py --bundle-dir <带安装脚本的解压目录> --evidence-dir <新证据目录>`，用 backend Python 运行；它创建独占Linux runner、Nginx/PG和网络/卷，通过真实PTY输入合成密码，不操作现有本机服务。部署脚本自身只支持Linux root与本机Docker socket。命令、结果、故障及未验证项见 [安装器交付记录](../docs/delivery/2026-11-23-server-installer/report.json)。

`integration/verify_postgres_compatibility.py` 使用独占临时 PostgreSQL 17.11 验证普通角色、新库迁移和后端回归；`integration/verify_shared_stack.py` 使用独占 Docker 网络、PostgreSQL 17.11、Nginx 1.31.1、实际应用镜像及 `/autojobs/` 静态产物，验证 HTTPS、登录 Cookie、上传、查询、API 换 IP、原站点保留和 control 出网路由。它调用 `shared_agent_probe.py` 验证真实执行端的注册/身份/心跳/命令接口，调用 `shared_browser_probe.mjs` 验证六个页面。证据目录必须是新目录；只清理各验证器自己创建的资源。完整命令和实测边界见 [共享部署交付记录](../docs/delivery/2026-11-23-shared-server/report.json)。

依赖使用已有 backend/agent 虚拟环境，不合并两套依赖。Windows 上，包构建和清理故障测试在 backend 环境执行；配对窗口测试需要 agent 环境中的 pywin32：

```powershell
$env:PYTHONUTF8 = '1'
& apps/backend/.venv/Scripts/python.exe -m pytest tests/integration/test_server_bundle.py tests/integration/test_lan_bundle.py tests/integration/test_shared_stack_failures.py -q
& apps/agent/.venv/Scripts/python.exe -m pytest tests/integration/test_pairing_dialog.py -q
```

Agent 全套 Windows 测试需要整机唯一 worker 锁空闲；先确认没有活动任务或计划派发，再安排本机测试窗口，并在结束后恢复服务。不要通过跳过测试或修改锁实现回避冲突。共享环境验证不访问用户服务器、不发送真实钉钉，也不代表已验证服务器 Compose 2.27.1、公共证书或真实脚本执行结果。
