# 项目工具

使用 Python 3.11+ 标准库，无需安装额外包。在项目根目录执行：

```text
python scripts/init_project.py --name my-project --description "项目说明"
python scripts/check_project.py
python -m unittest discover -s tests/unit -v
```

- `init_project.py`：校验全部输入后维护元数据，独占创建缺失的 `.env`，不覆盖已有 `.env`。无参数执行保留元数据。配置更新使用同目录临时文件和原子替换；替换失败会尝试撤销本次新建的 `.env` 并清理临时文件。不提供并发初始化或断电恢复保证，请单进程运行。
- `init.ps1`：需要 PowerShell 7.3+；优先查找 `python`，其次 `py -3`，保留引号等参数内容并传递退出码；不修改执行策略。旧版会明确拒绝，请直接使用 Python 入口。
- `check_project.py`：只读检查必要文件/目录与配置格式；不读取 `.env`，不自动执行配置中的命令，不扫描业务代码或替代安全审计。删除或调整模板的强制目录时，应同步更新本脚本的清单和测试。
- `project_support.py`：配置校验的唯一实现，供两个入口使用。配置 JSON 使用 UTF-8，接受 UTF-8 BOM；写回时采用无 BOM 的 UTF-8。

上述模板工具总是定位脚本所在项目，不依赖当前工作目录。不接受任意输出目录参数，不创建 Git 仓库，不提交、推送、安装依赖或部署。失败返回非零退出码，不打印配置内容或环境变量。初始化的输入文件与 `.env` 不接受符号链接。

## 本地平台辅助入口

- `start_lan_host.ps1` / `stop_lan_host.ps1`：局域网 HTTPS 设备入口，复用本机 API，管理路径不对局域网开放。`lan_host_firewall.ps1` 为管理员手动增删单个子网/程序/端口规则。详见 [双机联调手册](../docs/runbooks/lan-pilot.md)。
- `build_lan_agent_bundle.py`：从运行 wheel 构建离线执行端 ZIP；`--server-url` 可带 `/autojobs` 应用前缀，云端公共证书模式省略 `--ca-file`，局域网自签证书模式提供公共 CA。两种模式均验证 TLS，不打包私钥。`lan_agent_bundle/` 为 Windows PowerShell 5.1 启动、状态及优雅停止模板。
- `build_lan_examples.py`：生成网页操作、Excel 合并和预期失败的四个联调包，素材均为合成数据。
- `build_baidu_keyword_package.py`：生成无表头 Excel 按列搜索百度并保存整页截图的任务 ZIP；复用 SDK、浏览器辅助代码和已登记依赖。运行 `python -m scripts.build_baidu_keyword_package --destination data/tmp/baidu-keywords-new`，输出目录必须不存在；参数、成功通知开关与现场验证限制见 [任务说明](../examples/baidu_keywords/README.md)。

- `start_local.ps1` / `stop_local.ps1`：启动/停止本机开发服务；前置配置、进程归属检查和数据保留边界见 [完整运行手册](../docs/runbooks/platform-local-acceptance.md)。启动器会启动本项目开发数据库容器，但不迁移或创建账号；只监听本机。
- `build_example_packages.py`：将仓库内隔离样例与现有标准库SDK打包到 `data/tmp/example-packages/`，不执行任务。可从中台上传，验证返回值、日志、失败及停止。

- `build_server_bundle.py`：从已经构建的 Linux amd64 后端镜像、前端 `dist` 和明确列出的共享部署模板及安装脚本生成离线服务器包。命令为 `python scripts/build_server_bundle.py --output data/tmp/AutoJobs-Server-<release> --image autojobs-server:<release> --frontend-dir apps/frontend/dist`。父目录须存在，交付目录、同级 `.tar.gz` 和 `.SHA256SUMS.txt` 任一已存在即拒绝覆盖；归档带单一同名顶层目录。`manifest.json` 记录镜像身份、Git 基准、未提交状态及负载文件哈希（自身由归档校验覆盖）。拒绝前端隐藏文件、非静态文件、源映射、链接和私钥标记；不复制本机 `.env`、运行账本或设备身份，不构建、不部署、不上传。Docker 导出需本地 Docker 可用，源产物需要先完成构建与验证。模板和安装步骤见 [复用既有服务的部署说明](../config/deploy/SHARED_DEPLOY.md)。

## project.config.json 格式

| 字段 | 约束 |
| --- | --- |
| `format_version` | 整数 `1` |
| `project.name` | 1~63 字符，小写字母开头，小写字母、数字、单个连字符；首尾不能是连字符 |
| `project.description` | 字符串，最多 500 字符，允许空字符串 |
| `stack.backend/frontend/jobs` | `null` 为未选型；已选型填写非空技术栈与版本说明 |
| `verification.build/lint/typecheck/unit/integration/e2e` | 字符串数组，每条命令非空；空数组为未登记 |

固定字段不允许多余键，防止拼写错误被静默忽略。业务命令登记时包含正确工作目录与真实入口；不要把凭据写进命令。执行前由人或 Codex 按任务范围核验命令内容。
