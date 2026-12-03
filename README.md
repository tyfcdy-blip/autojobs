# autojobs 自动化脚本控制中台

2.1.1新增文档中心及任务专属API文档下载：集中提供入门、执行电脑接入、参数/脚本规范、完整Skill、SDK、HTTP示例与[系统更新日志](docs/user/changelog.md)。支持二级页签、在线阅读、章节与复制，统一Logo/版本署名；分页默认10条，可选20/50；任务列表和详情可选择已有令牌或创建新令牌后下载API文档，Skill下载自动校验。见[最新界面优化记录](docs/delivery/2026-12-03-task-docs-usability/report.md)、[使用与维护说明](docs/runbooks/document-center.md)。本轮不改数据库或现有任务配置。

2.1.1服务器更新包：[保留配置更新命令](docs/runbooks/v2.1.1-production-upgrade.md)、[发布验证报告](docs/delivery/2026-12-03-v211-release/report.md)。本地打包与演练不代表生产已执行；现场状态以服务器`upgrade.sh status`和用户验收为准。

共享站点在上次发布后已有include变化的本次现场，使用[r3兼容更新说明](docs/runbooks/v2.1.1-shared-site-recovery.md)：显式批准已核对的站点摘要，保留其它项目和历史记录；AutoJobs片段不变时不写配置、不重载Nginx。[修复与复验记录](docs/delivery/2026-12-03-v211-site-recovery/report.md)。

同事用Skill已适配2.1：[安装/更换与新项目用法](docs/runbooks/autojobs-skill-new-project.md)、[分发和验证记录](docs/delivery/2026-12-02-v2.1-skill/report.md)。保留原MCP部署流程，补充独立API令牌、外部HTTP触发及结果查询；旧有效MCP配置可继续使用。

2.1 开发新增[外部 HTTP API](docs/runbooks/external-api.md)：带独立API令牌触发任务并查询结果，已签发令牌可编辑任务白名单，运行记录区分手动/定时/API/MCP。实现与验证见[本轮报告](docs/delivery/2026-12-02-v2.1-api/report.md)。需要新增0005迁移，现有实例尚未自动更新。

2.1保留配置发布：[服务器更新命令](docs/runbooks/v2.1-production-upgrade.md)、[发布与恢复验证记录](docs/delivery/2026-12-02-v2.1-release/report.md)。本版从已有2.0/2.0.1更新，源码交付分支为`codex/v2.1`，正式推送和生产执行以最终回执为准。

2.0.1 新增钉钉渠道离线提醒等待时间（默认5分钟，恢复连接则静默）及渠道删除，见[使用说明](docs/runbooks/v2.0.1-notifications.md)。实际开发和验证状态见[交付记录](docs/delivery/2026-12-01-v2.0.1/report.md)，不表示生产已更新。

2.0.1 保留配置更新包支持从现有1.1或2.0更新，见[服务器命令](docs/runbooks/v2.0.1-production-upgrade.md)和[发布验证记录](docs/delivery/2026-12-01-v2.0.1-release/report.md)。GitHub当前交付分支为`codex/v2.0`，累计包含2.0与2.0.1；历史交付记录中的“未提交”是当时状态，实际推送以本轮最终回执及远端为准。

企业内部自动化脚本控制中台，现已实现任务上传分发、每日/Cron定时、同机串行队列、远程运行与停止、设备状态、环境管理、结果日志和钉钉通知。网页包含总览、任务管理、执行电脑、运行记录、环境管理、通知中心。2026-11-30已收到1.1中台生产升级完成回执；现场执行端更新和最终业务验收另行进行。

## 运行当前版本

2.0 开发新增远程 MCP 与授权令牌：中台“**MCP 接入**”页面生成、查看和撤销令牌，使用者通过 Skill 完成脚本上传、环境检查、运行、参数与每日/Cron定时。已增加“**账号管理**”和账号级任务归属：个人令牌只维护本人账号任务，平台管理员令牌管理全平台，管理员可选择个人/平台只读。见 [账号与令牌说明](docs/runbooks/accounts-and-tokens.md)、[2.0 使用说明](docs/runbooks/v2.0-mcp.md)、[MCP 架构与权限](docs/architecture/mcp-v2.md)。生产回执仍为 1.1；2.0 需要新增令牌、账号归属迁移和 MCP 代理配置，不可直接套用 1.1 的无迁移升级包。

2026-12-01 已完成2.0专用升级包及隔离的正常升级、迁移故障恢复、错库拒绝演练；生产尚待操作者执行。见 [服务器升级步骤](docs/runbooks/v2.0-production-upgrade.md) 和 [升级交付与测试证据](docs/delivery/2026-12-01-v2-production-upgrade/report.md)。原安装目录、账号、配对、任务定时及钉钉配置沿用。

2026-12-01 已启动本地2.0并准备7个演示任务，另新增两个普通成员和3个个人归属示例：[本地体验与测试数据](docs/runbooks/v2.0-local-acceptance.md)。网页入口 `http://127.0.0.1:5173/`，原本地账号沿用；包含一个已开启的每小时安全汇总计划，可在任务管理暂停。

交给维护人员的完整说明：[AutoJobs 中台操作手册](docs/runbooks/autojobs中台完整操作手册.md)。覆盖云端执行电脑接入、脚本上传、参数与输出目录、定时、运行记录、钉钉、巡检和排错，可将该 Markdown 文件单独转发；已更新至 1.1 实现；云端是否升级以实际部署为准。

共享服务器位于 `https://ai.muyaju.net/autojobs/`，复用现有 Nginx/PostgreSQL、独立数据库和 AutoJobs 容器。1.1使用r5保留配置升级包，现场状态为`complete`，公网首页与发布包一致，详见 [2026-11-30生产回执](docs/delivery/2026-11-30-v1.1-production/README.md)。既有执行端保持原安装、配置和配对，不用新目录重新配对替代升级；执行端侧的心跳容错及完整共享环境准备仍需单独更新。全新实例见 [共享部署说明](config/deploy/SHARED_DEPLOY.md)，旧 [2026-11-23交付记录](docs/delivery/2026-11-23-shared-server/report.json) 保留当时验证范围。

定时入口与参数优化：总览点击“已开启定时”，或进入“任务管理 → 定时任务”，可查看每日时间、下一次计划、执行电脑并直接启停/编辑。列表与详情分层显示；任务支持默认参数与本轮覆盖，路径填写执行电脑的绝对路径。使用说明见 [参数与路径示例](examples/parameters/README.md)，验证及执行端升级说明见 [本轮交付记录](docs/delivery/2026-11-20-usability-parameters/report.md)。

局域网双机试点请看 [解压安装与联调操作](docs/runbooks/lan-pilot.md)：本机中台提供 HTTPS 设备入口，另一台电脑通过离线执行端包配对；附网页操作、Excel 合并和异常通知示例。实际验证记录见 [局域网交付报告](docs/delivery/2026-11-20-lan-pilot/report.md)。

本地开发从 [完整本地运行与验收手册](docs/runbooks/platform-local-acceptance.md) 启动数据库、API、控制进程、网页和执行端。详细命令见 [中台 API](apps/backend/README.md)、[中台网页](apps/frontend/README.md) 和 [Windows 执行端](apps/agent/README.md)。早期试点使用Windows 11；这部分历史本地证据不代替当前生产业务验收。

本轮范围与结果见 [完整平台交付记录](docs/delivery/2026-11-20-platform-completion/report.md)。关闭网页或本机窗口不会停止独立 worker；结果通过独立事件补传，心跳不替代业务成功。当前未安装登录后自启动或托盘组件，重启电脑后按手册启动。原 [M0](docs/delivery/2026-11-19-agent-m0/report.md)、[M1A](docs/delivery/2026-11-20-m1a-device-monitoring/report.md) 记录保留当时事实。

## 产品设计入口

- [产品需求文档](docs/product/automation-control-platform-prd.md)：背景、已确认需求、首期范围、页面和流程建议、验收用例、待决事项。
- [主要页面视觉原型](docs/product/prototypes/v0.1/README.md)：四张中台页面效果图，以及执行电脑上的本地执行端窗口。
- [脚本接入与编写规范](docs/standards/script-integration.md)：单次入口、结果约定、停止与恢复边界；当前接口见 [平台契约](apps/backend/API_CONTRACT.md)，可运行任务包见 [验收示例](examples/platform/README.md)。
- [技术路线与架构方案](docs/architecture/automation-control-platform-technical-design.md)：推荐 Python + Vue 中台和独立 Windows 执行端，含高 Star 项目比较、状态与协议设计、部署和分阶段验收。
- [技术路线调研交付记录](docs/delivery/2026-11-19-architecture/report.md)：本轮官方来源、文档检查和独立复核范围。
- [本次文档交付记录](docs/delivery/2026-11-19-product/report.md)：文档检查与评审证据，不代表产品功能已实现。

目标部署为阿里云 Linux Docker 中台和专用 Windows 执行电脑。Docker 配置见 [部署说明](config/deploy/README.md)，云端域名、TLS、真实机器人及业务脚本需最终验收。以下命令仅用于模板工具，运行产品请使用上面的运行入口。

## 立即开始

需要 Python **3.11 或以上版本**。在项目根目录运行，适用于 Windows、macOS 和 Linux：

```text
python scripts/init_project.py --name autojobs --description "我的长期开发项目"
python scripts/check_project.py
python -m unittest discover -s tests/unit -v
```

Windows 使用 PowerShell **7.3 或以上版本**时，也可使用以下入口（旧版直接使用 Python 命令）：

```powershell
./scripts/init.ps1 -Name autojobs -Description '我的长期开发项目'
```

初始化仅更新 `project.config.json` 中的名称和描述，并在 `.env` 不存在时从 `.env.example` 创建它；不会覆盖已有 `.env`，不会安装依赖、创建业务代码或执行 Git 操作。可重复运行。名称使用小写英文字母开头、数字及单个连字符，最长 63 字符，如 `my-project`；省略参数则保留现有元数据。项目名称以配置文件为准，README 标题可手动修改。

本项目现已初始化 Git，主分支为 `main`，远程仓库为 [tyfcdy-blip/autojobs](https://github.com/tyfcdy-blip/autojobs)。首次导入保留 GitHub 已有初始提交；历史交付记录中“尚无 Git”描述的是当时状态。初始化脚本仍不自动执行 Git 操作。如果 PowerShell 策略限制脚本运行，直接使用 Python 入口，不必更改系统策略。

## 项目同步与 1.1

旧版源代码已归档到 GitHub 的 `codex/v1.0-baseline-20261128`，基准 `d8c2458`。1.1 已推送至 `codex/v1.1`，提交 `b75e99f`；2.0 在独立 `codex/v2.0` 开发。1.1 升级边界见 [版本说明](docs/runbooks/v1.1-upgrade.md)，验证证据见 [交付记录](docs/delivery/2026-11-28-v1.1/report.md)。1.1 已有生产实例使用 [保留全部配置升级说明](config/deploy/UPGRADE.md)，升级验证和最终产物见 [生产升级记录](docs/delivery/2026-11-28-v1.1/production-upgrade-report.md)，不要重新运行全新安装入口。

Windows 上可用以下同步入口。每次读取当前系统代理，不写死端口，不修改全局配置，使用官方 GitHub 仓库与既有凭据管理器：

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File scripts/github_sync.ps1 -Action check
```

需要拉取远端信息时把 `check` 改为 `fetch`；明确要推送当前分支时改为 `push`。它不自动提交或合并。代理软件仍需运行；PAC 自动代理脚本需先改用代理软件的 HTTP 系统代理。

## 目录地图

```text
autojobs/
├── AGENTS.md                 Codex 的执行规则与门禁
├── README.md                 项目入口
├── project.config.json       项目元数据、技术栈和业务验证命令登记
├── .editorconfig             基础编辑格式
├── .gitattributes            文本与换行约定
├── .gitignore                配置、凭据、构建产物与缓存排除
├── .env.example              无凭据的本地环境示例
├── .github/                  PR/Issue 模板、模板工具 CI
├── apps/
│   ├── backend/              FastAPI 认证/设备服务、PostgreSQL 迁移与测试
│   ├── frontend/             Vue 中台登录、设备页面、组件及浏览器测试
│   ├── mcp/                  2.0 MCP 工具、资源与协议测试，由后端托管远程入口
│   ├── jobs/                 独立批处理预留，当前未启用
│   └── agent/                Windows 执行端、可选心跳、只读窗口与测试
├── packages/protocol/        后端与执行端共用的设备通信协议
├── config/                   非敏感说明及本机 PostgreSQL Compose
├── scripts/                  初始化和检查工具
├── tests/
│   ├── unit/                 当前模板工具的自动化测试
│   ├── integration/          真实服务夹具及数据库备份恢复测试
│   └── e2e/                  预留（当前浏览器测试随 frontend 维护）
├── docs/
│   ├── product/              产品需求、验收设计与待决事项
│   ├── architecture/         架构、模块边界和待决事项
│   ├── standards/            工程、测试、安全、Git 规范
│   ├── runbooks/             开发、发布和回滚操作说明
│   ├── decisions/            架构决策记录（ADR）
│   ├── templates/            任务、测试、审查和变更计划模板
│   └── delivery/             每次任务的实际计划、证据和交付记录
├── data/
│   ├── samples/              可提交的脱敏样本说明
│   └── tmp/                  忽略的本地临时数据
└── logs/                     忽略的本地日志
```

预留目录的 README 或 `.gitkeep` 使目录可被 Git 保留，并不表示模块已经实现。共享协议有后端与执行端两个实际调用方，其余公共能力按真实需求提取。

## 开始第一个开发任务

1. 阅读 [AGENTS.md](AGENTS.md) 和 [文档导航](docs/README.md)，确认真实目标、范围和验收证据。
2. 从 [任务模板](docs/templates/task.md) 与 [测试计划](docs/templates/test-plan.md) 建立本次 `docs/delivery/<日期>-<任务>/` 记录；小任务可合并为一个文件。
3. 确定技术栈、目录和环境，在 [架构文档](docs/architecture/README.md) 及 `project.config.json` 中登记；有权衡的决定写入 [ADR](docs/decisions/README.md)。
4. 在相应应用目录初始化真实项目，使用该技术栈的正式依赖清单和锁文件，登记可执行的构建、检查和测试命令。
5. 执行实际测试、记录退出码和结果；修改公共行为或数据前按 AGENTS 的门禁确认。完成后填写 [测试报告](docs/templates/test-report.md) 和 [审查记录](docs/templates/review.md)。

`project.config.json` 的 `verification` 是**业务命令登记表**，检查脚本仅校验格式并显示登记状态，不执行其中的命令。空数组表示未配置，不代表无须测试；不要登记尚不存在的命令。模板自身的验证入口如下。

## 验证边界

```text
python scripts/check_project.py
python -m unittest discover -s tests/unit -v
python -m compileall -q scripts tests
```

检查包括模板必要文件、目录和元数据；测试覆盖模板脚本的成功/失败行为、幂等和已有文件保护。模板检查通过不代表执行端、云端 API、UI、安全或性能验证通过。应用构建、真实 PostgreSQL/API 与浏览器测试命令见各应用 README 及 M1A 手册。

`.github/workflows/template-check.yml` 在推送、PR 或手动触发时运行模板检查和测试；它仅在托管到 GitHub 并启用 Actions 后生效。此模板不包含部署动作，不代表远程 CI 已执行。第三方 Action 的来源和固定版本见 [来源记录](docs/delivery/third-party.md)。

## 配置、数据与授权

`.env`、本地日志和临时数据不纳入版本管理。示例配置只提供无敏感信息的键，不自动向进程注入环境变量。不要把真实用户数据放进 `data/samples/`；详见 [安全规范](docs/standards/security.md)。

未预设项目许可证、维护人账号、远程仓库或生产环境。对外分发前由所有者决定许可证与维护方式。Codex 自检通过不等于开发自测确认、人工代码评审、CI 验证或发布审批通过。
