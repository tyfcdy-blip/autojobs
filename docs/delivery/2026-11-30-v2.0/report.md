# AutoJobs 2.0 远程 MCP 与授权 Skill 交付记录

日期：2026-11-30。模式：全过程开发。等级：L3，涉及凭据、权限、数据库迁移和远程任务操作。

## 一、任务闭环

**本地开发与自动化验证完成，AI 自检有条件通过；生产仍为 1.1，未部署 2.0。** 本轮没有连接生产数据库、修改生产配置或发送真实钉钉消息。

1.1 已推送至 GitHub 的 `codex/v1.1`，提交为 `b75e99f44a8f02a2766ffa507a741e2ca8bb1aa2`。生产升级回执、公网只读检查和源文件核对见 [1.1 回执](../2026-11-30-v1.1-production/README.md)。没有合并到 `main`。2.0 在该提交上创建 `codex/v2.0`，本轮新增内容尚未 commit/push。

用户确认采用服务器提供远程 MCP、中台生成认证令牌、使用者携带令牌和 Skill 操作同一环境。本轮实现 25 个工具，覆盖设备查询/配对/撤销，任务及版本上传，参数、环境检查/准备、运行、结果、停止/取消，每日/Cron 定时和通知维护。没有加入远程任意命令、服务器文件读取、数据库管理或系统升级工具。

中台新增“MCP 接入”页面：生成令牌、设置有效期、选择权限、查看和撤销。权限按已告知用户的默认方案分只读、任务维护、管理员三档；令牌管理仍只允许网页登录管理员操作。完整令牌仅生成时显示，数据库只存摘要，支持到期和撤销。使用者不需要管理员密码，也不需要本地启动 MCP 服务。

| 需求/里程碑 | 实现位置 | 用例与证据 | 结果/边界 |
| --- | --- | --- | --- |
| M2-01 / V2-02 令牌与权限 | `apps/backend/src/autojobs/services/mcp_tokens.py`、`persistence/mcp_tokens.py`、`api/mcp_token_routes.py`、`mcp_bridge.py` | `test_mcp_tokens.py`，真实 PostgreSQL；权限/过期/撤销/CSRF/伪造身份/并发锁 | 通过；撤销不终止已经提交的任务 |
| M2-01 / V2-02 中台入口 | `apps/frontend/src/components/McpAccessPage.vue`、`McpTokenEditor.vue`、`mcpContracts.ts` | 6 项新组件测试；真实 Edge 生成/隐藏/关闭/撤销/刷新/移动宽度 | 通过；未进行用户人工验收 |
| M2-02 / V2-01、03、07、08 协议和工具 | `apps/mcp/src/autojobs_mcp/`、后端远程挂载和桥接 | 96 项工具测试、后端 HTTP 测试；SDK、输入边界、有限超时、脱敏、权限前置、线程卸载 | 通过；不允许外部 HTTP 头伪造内部身份 |
| M2-02 / V2-04、05、06 参数/执行/定时 | 工具复用既有 REST 与业务服务 | `test_mcp_http.py`：实际 HTTPS 上传 helper、实际脚本子进程、写文件与结果、幂等、Cron 生成与暂停 | 通过；设备协议接收与环境报告受控模拟，未运行真实 Agent 监督进程 |
| M2-03 / V2-09 Skill 分发 | `skills/autojobs-automation/`、`scripts/build_mcp_bundle.py` | 32 项包/上传测试、官方 Skill 校验、独立解压和场景试用 | 通过；最终交付 release-02，不包含凭据或生产业务脚本 |
| M2-04 / V2-03 代理上传 | `config/deploy/nginx.shared.conf.template`、`nginx.conf` | 实际 Nginx 1.31.1：16MiB ZIP 编码后超过20MiB可上传，MCP 28MiB限额与旧REST 20MiB限额分别生效 | 通过；只增加精确 MCP 路径限额 |
| M2-04 / V2-10 兼容和恢复 | `0003_mcp_tokens.py`、旧接口/协议保持 | 隔离 PostgreSQL 合成旧表、序列及钉钉密文迁移前后核对，降级/升级后解密正常；最终后端全量回归 | 本地迁移兼容通过；未完成生产备份恢复或旧1.1镜像恢复启动演练 |
| M2-04 / 独立复核 | 全部新增模块及受影响边界 | [安全/兼容独立复核](independent-security-review.md)、[Skill 场景复核](skill-forward-review.md) | 有条件通过，无未关闭 P0/P1；生产发布门禁仍未满足 |

计划、前置数据、输入和预期见 [测试矩阵](plan.md)。新增自动化用例与历史业务回归均保留，未删除失败测试或降低断言。

## 二、测试证据

### 环境与数据

Windows 11、Python 3.12.7，隔离 PostgreSQL 17.11，真实本地 TLS、Edge 和 Docker Nginx 1.31.1。每个数据库用例使用独立随机 schema，测试账号、任务、设备和通知均为可识别合成数据。真实数据库、MCP SDK、业务服务和脚本执行不 mock；网络故障与设备协议边界采用受控测试实现。实际环境见 [environment.json](environment.json)。本轮独占数据库容器已移除，代理测试容器及网络已清理；既有本地运行环境未清理或改动。

最终不重复计数结果为 **509 通过、0 失败、3 跳过**。3 项跳过来自模板工具的 Windows 符号链接平台条件；后端、MCP、前端及 Skill 测试均无跳过。独立复核的额外探针和针对性重测不加进此总数。

| 范围 | 最终结果 | 证据 |
| --- | --- | --- |
| 后端完整回归，含迁移、权限、并发、HTTPS、真实代理及浏览器 | 216 通过 / 0 失败 / 0 跳过，75.728秒，退出0 | [backend-tests.xml](backend-tests.xml) |
| MCP 工具与协议 | 96 通过 / 0 失败 / 0 跳过，退出0 | [mcp-tools-final.xml](mcp-tools-final.xml) |
| 前端组件与既有界面回归 | 141 通过，12个测试文件，退出0 | 本轮命令执行输出；新增 `apps/frontend/tests/mcp-access.test.ts` |
| Skill 打包、输入边界和上传 | 32 通过 / 0 失败 / 0 跳过，退出0 | [skill-bundle-tests.xml](skill-bundle-tests.xml) |
| 模板工具 unittest | 24 通过 / 0 失败 / 3 跳过，退出0 | 本轮命令执行输出；`tests/unit/` |
| 静态/类型检查 | Ruff、MyPy、Vue typecheck 通过，退出0 | 后端38个源码文件、MCP9个源码文件及前端 |
| 构建 | 后端/MCP wheel与sdist、`/autojobs/`前端、本地服务器镜像均通过 | [container-build.json](container-build.json)；镜像内47个Python源码文件与当前源码一致 |
| UI 与 Skill 静态校验 | Edge真实页面及390px宽度通过；源目录和最终解压Skill校验通过 | [mcp-ui.json](mcp-ui.json)、`screenshots/`、本轮校验输出 |

主要实际命令如下，均在仓库根目录执行，退出码均为0。XML中记录测试数量和失败信息；命令退出码来自实际工具输出，不伪称XML自带退出码。

```text
uv run --project apps/backend --frozen pytest apps/backend/tests -q --tb=short --junitxml=docs/delivery/2026-11-30-v2.0/backend-tests.xml
uv run --project apps/mcp --frozen pytest apps/mcp/tests -q --junitxml=docs/delivery/2026-11-30-v2.0/mcp-tools-final.xml
uv run --project apps/backend --frozen pytest tests/integration/test_mcp_bundle.py -q --junitxml=docs/delivery/2026-11-30-v2.0/skill-bundle-tests.xml
pnpm --dir apps/frontend test
pnpm --dir apps/frontend typecheck
pnpm --dir apps/frontend build
uv run --project apps/backend --frozen mypy --config-file apps/backend/pyproject.toml apps/backend/src
uv run --project apps/mcp --frozen ruff check apps/mcp/src apps/mcp/tests
uv run --project apps/mcp --frozen mypy --config-file apps/mcp/pyproject.toml apps/mcp/src
uv build --project apps/backend --out-dir data/tmp/v2-backend-build
uv build --project apps/mcp --out-dir data/tmp/v2-mcp-build-final
python scripts/check_project.py
python -m unittest discover -s tests/unit -v
python -m compileall -q scripts tests
git diff --check
```

后端最终回归设置 `PYTHONUTF8=1`、`AUTOJOBS_TEST_DOCKER_MCP=1`、`AUTOJOBS_MCP_UI_EVIDENCE=D:/codex/autojobs/data/tmp/v2-ui-evidence`，数据库连接仅从忽略目录的私密文件注入子进程 `AUTOJOBS_TEST_DATABASE_URL`。不在报告保存连接串。前端生产构建使用 `VITE_BASE_PATH=/autojobs/`。真实 MCP HTTPS/辅助上传信任测试专用 CA；浏览器 UI 对临时自签证书的例外不进入产品配置。

### 交付物

- Skill：`data/tmp/v2-skill-release-02/AutoJobs-MCP-Skill-2.0.0.zip`，17,224字节，SHA256 `9febd5944bfc78806a2c8b940b79d7908bccfa11e1343151c0108f1c73e1f571`。相邻 `.SHA256SUMS.txt` 可校验；ZIP内11个白名单文件，无真实令牌、Webhook或业务配置。
- 本地服务器镜像：`autojobs-server:2.0.0-local-mcp`，只用于本轮构建核对，**不是已部署生产服务，也不是可直接执行的保配置升级包**。
- [使用手册](../../runbooks/v2.0-mcp.md)、[架构与授权边界](../../architecture/mcp-v2.md)、本报告及自动化证据。
- [source-sha256.json](source-sha256.json) 保存51个本轮源码/配置/测试文件的原始字节摘要；[artifacts.json](artifacts.json) 保存最终包和镜像标识。报告等文档不纳入源码摘要。

## 三、问题与风险

### 已修复并复验

| 编号/等级 | 问题与修复 | 复验 |
| --- | --- | --- |
| SEC-01 / P1 | 原20MiB代理限制不足以容纳20MiB任务包的Base64消息；精确MCP路径改为28MiB，其余REST不变 | 真实Nginx上传和双边界测试通过，已关闭 |
| SEC-02 / P2 | 异步工具内解码ZIP会阻塞事件循环，且鉴权晚于昂贵校验；增加权限前置、限并发工作线程和业务事务重验 | 新增3项工具测试及后端真实权限测试通过，已关闭 |
| 生命周期 / P1 | SDK transport复用造成重复/并发应用生命周期失败；改为每lifespan独立创建，通过ASGI状态分发 | 早期200项中11失败保留；最终216项全通过，已关闭 |
| SF-N2 / P2 | Skill辅助文件名上限240与服务端200不一致；统一前置检查为200 | 最终32项包测试含边界拒绝；最终包已重新构建为release-02，已关闭 |

历史失败证据保留于 `backend-tests-initial.xml`、`mcp-e2e-initial.xml`、`mcp-e2e-fixture-network-failure.xml`。代理fixture最初错误使用Docker默认bridge，缺少模板所需DNS；改用独占命名网络后真实代理复验通过。环境报告fixture最初提供`ok`而非原协议的`ready`，已修正fixture；浏览器定位器已按真实可访问名称修正。上述测试准备问题没有通过修改业务校验或跳测掩盖。

### 残余边界与发布门禁

1. **生产2.0升级未执行。** 新迁移仅增加令牌表，但必须单独制作/验证保配置升级步骤，备份数据库与配置，迁移后核对旧账号、配对、参数、定时、通知密钥及文件，再切换代理和应用。不能直接沿用1.1的无迁移升级器。
2. 本地降级/升级证明合成旧业务表、序列和密钥解密保持，不证明生产全量数据恢复或旧1.1镜像恢复启动。删除新令牌表会丢失2.0令牌，不能称为无损回退；生产部署前需完成应用和数据库恢复演练。
3. 真实Windows Agent进程监督、生产MCP连接、真实环境安装、真实群通知、长时间负载及用户最终业务验收未验证。已执行的脚本子进程和受控设备协议不能替代这些证据。
4. P2既有并发编辑边界：任务配置沿用完整PUT，无ETag乐观锁。使用者更新前需读取并明确完整配置，避免同时编辑同一任务；本轮未改变公共更新语义。
5. P2模板适用边界：示例采用新文件排他创建，重复写相同固定输出文件会失败。真实定时脚本需按业务选择幂等、覆盖、追加或日期文件策略。独立试用验证了同内容幂等脚本，但未改写模板的安全默认行为。
6. 令牌权限是同一中台内的操作范围，不是账号/任务租户隔离。任务维护令牌可管理该环境内任务；不要将其解释成仅允许操作本人创建的任务。撤销令牌不自动取消已经提交的运行或定时。
7. CI查询因GitHub API速率限制返回403，未验证CI；2.0未推送，无2.0远端CI结论。人工代码评审及发布批准未执行。项目尚未指定开源许可证，Skill分发不擅自赋予开源许可。

## 四、质量状态

| 状态项 | 结果 |
| --- | --- |
| Codex 开发完成 | 是，本地远程MCP、授权页面、25项工具、Skill及文档完成；不包括生产2.0部署 |
| 测试计划/用例已生成 | 是，计划矩阵、源码用例及本报告可追踪 |
| 自动化测试已执行 | 是，509通过、0失败、3平台条件跳过；构建/静态检查通过 |
| 人工验证已执行 | 本轮2.0未执行；自动化Edge不等于人工验收 |
| 剩余未验证项 | 生产升级/恢复、真实Agent监督闭环、真实群、长时负载、用户业务验收 |
| 独立复核通过 | 有条件通过，安全/兼容与Skill均有独立记录，无未关闭P0/P1 |
| CI 通过 | 未验证；2.0尚未推送 |
| 开发最终确认 | 等待用户最终自测确认，Codex不代为确认 |
| 人工代码评审通过 | 未执行/未验证 |
| 允许发布 | 本地交付完成；生产发布门禁未完成，未部署 |

AI 自检结论：**有条件通过（本地开发交付）；生产发布尚未通过门禁。** 下一门禁为用户本地验收、人工专项复核，以及单独的生产保配置升级与恢复验证。

**Codex 自检通过不等于开发自测确认、人工代码评审、CI 验证或发布审批通过。**
