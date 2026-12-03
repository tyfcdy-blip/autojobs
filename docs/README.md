# 项目文档导航

2.1.1界面优化：[在线阅读/品牌/全局分页计划](delivery/2026-12-03-document-reading/plan.md)、[交付和验证](delivery/2026-12-03-document-reading/report.md)、[独立复核](delivery/2026-12-03-document-reading/independent-review.md)。

2.1.1文档中心：[平台用户资料维护源](user/getting-started.md)、[按版本更新日志](user/changelog.md)、[入口与资料发布维护](runbooks/document-center.md)、[最新任务入口/布局/分页验证](delivery/2026-12-03-task-docs-usability/report.md)、[首次测试与交付](delivery/2026-12-03-v2.1.1/report.md)。

2.1.1服务器更新：[保留配置更新命令](runbooks/v2.1.1-production-upgrade.md)、[发布/演练与Git记录](delivery/2026-12-03-v211-release/report.md)、[工件与摘要](delivery/2026-12-03-v211-release/artifacts.json)、[独立复核](delivery/2026-12-03-v211-release/independent-review.md)。

2.1.1共享站点兼容恢复：[当前配置保留及r3命令](runbooks/v2.1.1-shared-site-recovery.md)、[修复/工件与复验结果](delivery/2026-12-03-v211-site-recovery/report.md)、[L3计划/授权与测试矩阵](delivery/2026-12-03-v211-site-recovery/plan.md)、[专项独立审查](delivery/2026-12-03-v211-site-recovery/independent-review.md)。

2.1同事用Skill：[安装/更换与新项目用法](runbooks/autojobs-skill-new-project.md)、[分发计划](delivery/2026-12-02-v2.1-skill/plan.md)、[包与测试记录](delivery/2026-12-02-v2.1-skill/report.md)。MCP基础流程兼容旧版，新增HTTP场景按需使用独立API令牌。

2.1外部API：[调用及令牌管理说明](runbooks/external-api.md)、[实施计划](delivery/2026-12-02-v2.1-api/plan.md)、[交付及验证](delivery/2026-12-02-v2.1-api/report.md)。本地开发与隔离验证，不代表生产已更新。

2.1保留配置升级：[FinalShell操作指南](runbooks/v2.1-production-upgrade.md)、[发布计划](delivery/2026-12-02-v2.1-release/plan.md)、[包/恢复/Git交付记录](delivery/2026-12-02-v2.1-release/report.md)。

2.0.1：[离线等待提醒与通知渠道删除](runbooks/v2.0.1-notifications.md)、[实施与验证记录](delivery/2026-12-01-v2.0.1/report.md)。

2.0.1更新包：[生产服务器操作](runbooks/v2.0.1-production-upgrade.md)、[保留配置发布及Git同步记录](delivery/2026-12-01-v2.0.1-release/report.md)。

本目录服务于需求澄清、实现、测试、审查和长期维护。项目已完成1.1中台生产升级回执，并在2.0开发分支增加远程MCP与令牌授权。生产部署在阿里云Linux Docker，执行端为Windows；各轮现场、自动化与生产证据以对应交付记录为准，不把历史描述或未来验收清单当作当前通过结果。

2.0入口：[远程MCP使用与Skill分发](runbooks/v2.0-mcp.md)、[架构/权限/迁移边界](architecture/mcp-v2.md)、[本轮计划](delivery/2026-11-30-v2.0/plan.md)、[交付及测试记录](delivery/2026-11-30-v2.0/report.md)。

2.0服务器升级：[操作步骤](runbooks/v2.0-production-upgrade.md)、[保留配置与恢复边界](../config/deploy/UPGRADE.md)、[2026-12-01升级包及实际演练证据](delivery/2026-12-01-v2-production-upgrade/report.md)。已完成本地隔离演练，生产执行回执待补。

新项目直接提需求：[安装Skill、编写脚本并部署自动执行](runbooks/autojobs-skill-new-project.md)。完整Skill自带平台说明、脚本规范、初始化模板、自测和部署流程。

账号与权限：[账号管理、个人任务归属和令牌范围](runbooks/accounts-and-tokens.md)，本轮实现与验证见[交付报告](delivery/2026-12-01-account-permissions/report.md)和[实施计划](delivery/2026-12-01-account-permissions/plan.md)。

用户人工验收：[2.0人工测试用例（56条）](runbooks/v2.0-manual-test-cases.md)、[测试结果填写表](runbooks/v2.0-manual-test-results.csv)。按必测、回归和条件用例执行，结果待测试人填写。

阅读顺序：仓库根 [README](../README.md) → [AGENTS.md](../AGENTS.md) → 本次任务涉及的标准与运行手册。任务冲突、权限和停止条件以根目录协作规则及当前用户授权为准。

## 按用途查找

**维护人员从这里开始：[AutoJobs 中台操作手册](runbooks/autojobs中台完整操作手册.md)**。一份 Markdown 覆盖执行电脑接入、脚本接入、参数、输出目录、定时、环境、记录、钉钉及日常排错，可直接转发。1.1 升级边界与回退见 [版本说明](runbooks/v1.1-upgrade.md)，已有实例操作见 [保留全部配置升级说明](../config/deploy/UPGRADE.md) 和 [升级验证记录](delivery/2026-11-28-v1.1/production-upgrade-report.md)。以下交付与阶段记录保留当时的验证范围，不替代当前现场验收。

服务器安装脚本：[安装及恢复操作](../config/deploy/SHARED_DEPLOY.md#使用安装脚本)、[安装器测试与交付记录](delivery/2026-11-23-server-installer/report.json)、[旧 Python 宿主引导修复](delivery/2026-11-23-container-installer/report.json)。脚本由服务器操作者运行，本地验证不代表云端已经部署。

共享服务器部署：[复用 Nginx/PostgreSQL 的安装说明](../config/deploy/SHARED_DEPLOY.md)、[2026-11-23 实施计划](delivery/2026-11-23-shared-server/plan.json)、[当时的验证及交付记录](delivery/2026-11-23-shared-server/report.json)。入口为 `https://ai.muyaju.net/autojobs/`，当前1.1升级状态见 [2026-11-30生产回执](delivery/2026-11-30-v1.1-production/README.md)，现场业务验收另行记录。

新增局域网双机试点：[安装与操作手册](runbooks/lan-pilot.md)、[实施计划](delivery/2026-11-20-lan-pilot/plan.md)、[验证与交付报告](delivery/2026-11-20-lan-pilot/report.md)。

当前完整版本优先阅读 [本地运行与最终验收](runbooks/platform-local-acceptance.md)、[平台接口](../apps/backend/API_CONTRACT.md) 和 [完整平台交付记录](delivery/2026-11-20-platform-completion/report.md)。M0/M1A 记录为历史阶段，2026-11-20 用户将最终试点改为当前 Windows 11 电脑。

| 用途 | 文档 |
| --- | --- |
| 了解自动化中台首期需求及待决事项 | [产品需求文档](product/automation-control-platform-prd.md) |
| 查看主要页面布局与操作入口 | [视觉原型 v0.1](product/prototypes/v0.1/README.md) |
| 把业务需求交给 AI 生成可上传脚本包 | [AI 脚本开发与接入规范（含完整 SDK）](standards/ai-script-integration.md) |
| 从无表头 Excel 读取关键词，百度搜索截图并由中台通知 | [百度关键词截图任务](../examples/baidu_keywords/README.md) |
| 为脚本接入统一结果和执行约定 | [脚本接入与编写规范草案](standards/script-integration.md) |
| 查看推荐技术栈、架构、协议和实施顺序 | [技术路线与架构方案](architecture/automation-control-platform-technical-design.md) |
| 比较高 Star 编排平台 | [平台调研与官方来源](architecture/research/orchestrators-2026-11-19.md) |
| 查看 Windows、浏览器、停止和环境准备限制 | [Windows 执行端专项调研](architecture/research/windows-agent-2026-11-19.md) |
| 查看技术文档检查与独立复核 | [技术路线交付记录](delivery/2026-11-19-architecture/report.md) |
| 运行当前本机执行端与窗口 | [执行端使用说明](../apps/agent/README.md) |
| 查看首阶段实现、测试和未验证门禁 | [M0 开发交付记录](delivery/2026-11-19-agent-m0/report.md) |
| 启动中台、配对执行电脑并运行真实联调 | [M1A 本地手册](runbooks/m1a-local-development.md) |
| 查看登录、设备监控接口与状态边界 | [M1A 接口契约](architecture/m1a-api-contract.md) |
| 查看本轮工作包及验收矩阵 | [M1A 实施计划](delivery/2026-11-20-m1a-device-monitoring/plan.md) |
| 查看本轮实际测试、复核及发布边界 | [M1A 交付记录](delivery/2026-11-20-m1a-device-monitoring/report.md) |
| 安排两台执行机的隔离兼容验证 | [Windows 10 现场验收](runbooks/windows-agent-m0-acceptance.md) |
| 复制测试包并逐台记录现场结果 | [Windows 10 测试包说明](delivery/2026-11-20-win10-validation/README.md) |
| 查看本次产品文档检查结果 | [文档交付记录](delivery/2026-11-19-product/report.md) |
| 明确模块归属与选型状态 | [架构与目录边界](architecture/README.md) |
| 编码、分层、兼容、依赖管理 | [工程规范](standards/engineering.md) |
| 风险分级、测试计划、用例和门禁 | [测试规范](standards/testing.md) |
| 配置、凭据、数据和安全边界 | [安全规范](standards/security.md) |
| 分支、变更范围、提交与审查 | [Git 协作规范](standards/git-workflow.md) |
| 首次使用和本地检查 | [本地开发手册](runbooks/local-development.md) |
| 准备发布与验证回滚 | [发布与回滚手册](runbooks/release-rollback.md) |
| 记录影响长期维护的决定 | [架构决策记录](decisions/README.md) |
| 记录需求和验收条件 | [任务模板](templates/task.md) |
| 设计测试和追踪覆盖 | [测试计划模板](templates/test-plan.md) |
| 保存实际执行结果 | [测试报告模板](templates/test-report.md) |
| 独立审查与问题追踪 | [审查模板](templates/review.md) |
| 跨阶段实施、兼容与回滚 | [变更计划模板](templates/change-plan.md) |

## 文档存放约定

- `docs/delivery/<任务编号>/`：已填写的任务、计划、测试报告、审查记录与脱敏证据。编号由项目自行约定，首次任务可以使用 `TASK-001`。
- `docs/decisions/`：已编号的架构决策，不用它替代普通任务记录。
- `docs/architecture/`：实际架构、模块关系、接口边界和数据流说明。确定设计后及时更新，保持与代码一致。
- `docs/product/`：产品需求、范围、验收设计与待决事项；已确认需求和建议设计明确区分。
- `docs/runbooks/`：可重复执行的操作步骤，包含前置条件、预期结果、失败处置及适用环境。
- `docs/templates/`：空白写作模板。复制后填写实际记录，不把原模板状态改成“通过”。

L1 小任务允许将任务、精简测试矩阵、结果和自检合并为一份交付记录；L2/L3 需要保留完整追踪关系。无需为每次修改机械复制全部模板。

## 维护规则

1. 修改业务行为、接口、配置或验证命令时，同步更新受影响文档。
2. 所有“通过”需要对应命令、输出或人工证据；没有证据填写“未验证”。
3. 链接优先使用仓库内相对路径，避免绑定某位开发者的本机位置。
4. 不提交凭据、真实个人信息、生产数据、未脱敏日志或来源不明附件。
5. 历史记录保留当时事实；后续修复通过追加记录或明确修订关联，不改写失败历史。
