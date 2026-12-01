# 2.0 账号管理与个人令牌交付记录

日期：2026-12-01。模式：全过程开发。等级：L3，涉及账号权限、任务归属、数据库迁移及并发撤销。规则版本1.0.0。

## 一、任务闭环

基准为`codex/v2.0`、HEAD `b75e99f44a8f02a2766ffa507a741e2ca8bb1aa2`。在前轮尚未提交的2.0实现上继续开发，保留既有修改。本轮没有commit、push、生产部署、生产数据库访问或真实群通知。1.1生产状态没有由本轮改写。最终工作区仍为未提交状态；[source-sha256.json](source-sha256.json)冻结87项变更/新增源码及配置文件摘要，包含前轮2.0工作，不将全部差异归于本轮。

已实现管理员网页账号管理：新增admin/member、分页查询、编辑角色、启停及重置密码。账号不删除、不改名；禁止自停用、自降权，保留可用管理员。账号停用、角色变化或重置密码撤销该账号的会话和令牌，保留任务及定时。

任务创建人由服务器记录为真实账号。网页与该账号任意令牌创建的任务共享归属，换令牌不改变所有权。个人维护令牌只能维护本人任务；平台管理员令牌仅管理员可签发，管理全部任务、设备及通知配置。所有人可签发个人只读令牌，管理员还可选择平台只读。MCP不提供账号管理和令牌签发接口。

| 需求/工作包 | 实现位置 | 用例与实际结果 | 状态 |
| --- | --- | --- | --- |
| ACC-01 / T01、T02、T05：账号、凭据、并发撤销 | backend的account_routes、accounts/auth/mcp_tokens服务 | account_management17项、令牌授权/账号API及最终回归；包含两管理员互停、旧会话等待密码/角色变更 | 完成 |
| ACC-02 / T03、T04：账号级数据范围 | services/access、任务/运行/通知服务、operation_routes和设备投影 | account_task_access8项及旧平台回归；详情/列表/分页/统计/版本/日志/停止/删除/通知/活动信息越权拒绝 | 完成 |
| ACC-01 / T06：历史兼容与迁移 | 0004_account_ownership | 旧配置一致、可信审计回填、未知/冲突归属null、降级拒绝及安全条件下回退重升；真实PG | 完成 |
| ACC-03 / T07：网页入口和权限交互 | AccountsPage、AccountEditor、PasswordResetDialog、McpAccessPage和相关契约 | 前端162项、类型检查及构建通过；含原141项和新增21项 | 完成 |
| ACC-04 / T08：真实HTTP与浏览器 | test_mcp_http、accounts_browser.cjs、mcp_browser.cjs | 1项HTTPS脚本上传/实际执行/定时链路，2项Edge端到端；账号/令牌/归属、390px视图无页面错误 | 完成 |
| ACC-04 / T09：实际本地升级和试用 | 既有start_local/stop_local、本轮忽略目录下验证助手 | 备份→隔离恢复→试迁移→本地升级；实际Windows Agent成功执行成员MCP任务；本地浏览器复核 | 完成 |
| ACC-04：Skill、说明与交付 | apps/mcp、skills/autojobs-automation、runbooks | MCP98项、Skill包32项，更新会话范围和操作说明 | 完成 |
| ACC-05：独立复核 | final-independent-review.md | 独立读取源码、测试时序和最终证据，无未关闭P0/P1 | 完成，AI复核 |

详细计划/前置/输入/预期见[plan.md](plan.md)，工作包记录见[账号实现](account-implementation.md)、[资源权限验证](resource-access-verification.md)、[前端验证](frontend-verification.md)，独立复核见[final-independent-review.md](final-independent-review.md)。所有结果以实际证据为限。

## 二、测试证据

环境：Windows 11，本项目锁定的Python3.12、Vue/Vitest/TypeScript和Edge；独占`postgres:17.12-bookworm`测试容器及每用例随机schema。数据库仅loopback；没有借用生产数据库。真实HTTP/MCP测试使用合成数据，前端组件测试模拟HTTP边界；端到端使用真实业务API和PostgreSQL。HTTPS脚本链路的执行端是协议接收端及真实模板脚本执行，不冒充Windows进程监督；后述本地成员任务另用既有真实Windows Agent验证。

| 最终验证集 | 通过 | 失败 | 跳过 | 退出码与证据 |
| --- | ---: | ---: | ---: | --- |
| 后端完整回归 | 245 | 0 | 0 | 0，[backend-final.xml](backend-final.xml)，128.56秒 |
| Vue组件 | 162 | 0 | 0 | 0，14文件；[实际工具输出转录](frontend-verification.md)，非原始终端日志 |
| MCP工具 | 98 | 0 | 0 | 0，[mcp-tools.xml](mcp-tools.xml) |
| Skill交付包 | 32 | 0 | 0 | 0，[skill-bundle.xml](skill-bundle.xml) |
| 模板工具 | 24 | 0 | 3 | 0，[template-tests.log](template-tests.log)；3项符号链接能力不支持 |
| 合计，不重复累计针对性复验 | **561** | **0** | **3** | 不包含手工/AI浏览器冒烟及实际Agent任务 |

最终主要命令均在仓库根目录执行；测试库URL由忽略目录私有文件注入环境变量，以下不展示秘密。后端全量运行启用`AUTOJOBS_TEST_DOCKER_MCP=1`，并设置两项UI证据目录，保证相关测试实际执行而非跳过。

```powershell
$env:PYTHONUTF8='1'
$env:AUTOJOBS_TEST_DATABASE_URL=(Get-Content data/tmp/account-permissions/database.json -Raw | ConvertFrom-Json).url
$env:AUTOJOBS_TEST_DOCKER_MCP='1'
$env:AUTOJOBS_ACCOUNT_UI_EVIDENCE=(Join-Path (Get-Location) 'data/tmp/account-permissions/ui')
$env:AUTOJOBS_MCP_UI_EVIDENCE=(Join-Path (Get-Location) 'data/tmp/account-permissions/mcp-ui')
uv run --project apps/backend --frozen pytest apps/backend/tests -q --tb=short --junitxml=docs/delivery/2026-12-01-account-permissions/backend-final.xml
uv run --project apps/mcp --frozen pytest apps/mcp/tests -q --junitxml=docs/delivery/2026-12-01-account-permissions/mcp-tools.xml
uv run --project apps/backend --frozen pytest tests/integration/test_mcp_bundle.py -q --junitxml=docs/delivery/2026-12-01-account-permissions/skill-bundle.xml
pnpm --dir apps/frontend test
pnpm --dir apps/frontend typecheck
$env:VITE_BASE_PATH='/autojobs/'
pnpm --dir apps/frontend build
uv run --project apps/backend --frozen ruff check apps/backend/src apps/backend/tests
uv run --project apps/backend --frozen mypy apps/backend/src
uv run --project apps/mcp --frozen ruff check apps/mcp
uv run --project apps/mcp --frozen mypy apps/mcp/src
uv build apps/backend --out-dir data/tmp/account-permissions/backend-build-final
uv build apps/mcp --out-dir data/tmp/account-permissions/mcp-build-final
python scripts/check_project.py
python -m unittest discover -s tests/unit -v
python -m compileall -q scripts tests
git -c core.safecrlf=false diff --check
```

Ruff通过，MyPy分别42/9个源文件通过，后端与MCP的wheel/sdist构建通过；前端`/autojobs/`构建产物为`index-VkDrwSWs.js`，SHA256 `9b4336d5a14efaeaf9e4f4a816dc807ebd69b75638fa06600f3ad5aa526102aa`。模板检查38文件/13目录通过。未升级依赖或执行端协议。根系统Python未安装pytest，尝试该解释器运行Skill测试时退出1、未执行用例；随后使用项目锁定虚拟环境执行上列命令，32项通过，没有另装依赖或忽略失败。

恢复/本地命令（非生产安装命令）：

```powershell
pwsh -NoProfile -File scripts/stop_local.ps1
uv run --project apps/backend --frozen python data/tmp/account-permissions/upgrade_local.py
pwsh -NoProfile -File scripts/start_local.ps1
uv run --project apps/backend --frozen python data/tmp/account-permissions/seed_members.py
node data/tmp/account-permissions/verify_local.cjs
```

最终均退出0；临时种子助手首跑因重复进入已打开的HTTP客户端而退出1，未创建账号或任务，改为统一上下文释放后复验成功。此修复不涉及产品代码，失败未算通过。

[local-upgrade.json](local-upgrade.json)记录了102424字节真实备份、SHA256、旧业务表行摘要和运行序列。先在独占容器创建独立恢复库，通过`pg_restore --no-owner --no-privileges --exit-on-error`恢复，核对旧列/序列、执行0004试迁移，再升级原本地数据库；两个迁移均未改变任何原有列。21条原任务记录的创建人均由可信审计回填；其中2条原已删除记录仍保留。

[local-members-evidence.json](local-members-evidence.json)记录了正常API创建两成员、网页与MCP创建3任务、跨账号拒绝和真实Windows Agent运行。成功轮次`7dcdd96f-9b76-4c04-842f-3ceccf5c5174`输出3行、数量合计10；验证令牌已撤销并确认401。

[local-browser.json](local-browser.json)、[local-final-state.json](local-final-state.json)及截图确认：原2管理员+2新成员，管理员当前可见22个未删除任务，alice仅见2个；本机执行电脑在线空闲、0在途，原每小时Cron保留，新3任务未开启定时，0通知渠道。恢复库验证不包含生产ACL、文件卷或整机恢复。

## 三、问题、兼容与风险

- **P1已关闭：旧Cookie等待密码重置/角色变更锁后可能放行一次。** 原JOIN可能读取旧会话快照。现取得User共享锁后用独立SQL重验会话；真实PG正反两种锁顺序、密码/角色场景及最终回归通过。见[account-concurrency-fix.xml](account-concurrency-fix.xml)与独立复核。
- **P2已关闭：任务列表查询预算回归。** 创建人和设备名称合并到原分页LEFT JOIN，保留空关联任务，不放宽原`<=5`断言；针对性9项及最终回归通过。
- **设备规模旧门禁已适配必要安全查询。** 10/1000台均固定2鉴权+1总览聚合，列表固定2鉴权+2业务查询。按SQL结构、顺序、行数、LIMIT/OFFSET精确验证，没有笼统放宽上限，时长不代表生产容量。见[device-scale-tests.xml](device-scale-tests.xml)。两次完整失败分别保留在`backend-initial.xml`、`backend-second.xml`，最终245项全通过。
- **兼容边界：** 原账号、任务配置、定时、版本包、配对和通知密文保留；历史归属不明时仅平台管理员管理。旧operator/readonly令牌收窄为personal，旧admin令牌保持platform，这是用户授权的权限调整，不声称旧令牌权限完全不变。
- **回滚边界：** 旧应用不理解成员/停用状态，不能直接回退旧应用对外服务。存在成员、停用账号或有效MCP令牌时禁止数据库降级；生产恢复必须配套应用/数据库/文件备份，并处理升级后新增数据。本轮没有制作或应用生产升级包。
- **隔离边界：** 中台任务访问控制不等于Windows文件/进程沙箱。共享Windows账号运行脚本仍使用该系统账号权限。停用账号不会自动停止既有任务或定时，操作界面和说明已提示。
- **未验证：** 生产2.0部署和负载、生产ACL/宿主文件恢复、真实业务和钉钉群送达、整机锁屏/重启、3项模板符号链接测试、用户人工验收、人工代码评审和CI。本轮不涉及金额、库存、支付，因此对应精度/余额门禁不适用；未改Windows执行监督实现，不重复宣称完成现场执行端专项验收。

## 四、质量状态和交接

| 状态项 | 结果 |
| --- | --- |
| Codex开发完成 | 是，本轮账号管理、归属和令牌范围已完成 |
| 测试计划/用例已生成 | 是，ACC-T01至T09及自动化用例 |
| 自动化测试已执行 | 是，561通过、0失败、3环境跳过；实际本地恢复和Agent执行另有证据 |
| 人工验证已执行 | 否；浏览器自动化及AI截图检查不等于用户人工验收 |
| 剩余未验证项 | 见上节明确边界 |
| 独立复核通过 | 是，AI独立复核源码与测试证据；非人工评审 |
| CI通过 | 未执行/未验证 |
| 开发最终确认 | Codex实施与自检已完成；用户最终确认待验收 |
| 人工代码评审通过 | 未执行/未验证 |
| 允许发布 | 本地已按授权更新供验收；生产发布未批准、未执行 |

AI自检结论：**有条件通过，可进行本地验收**。无未关闭P0/P1，仍有上述环境/人工/生产未验证项。下一门禁：用户本地验收；生产升级需单独制作并验证保留配置迁移与恢复流程。

本地入口`http://127.0.0.1:5173/`。原管理员密码沿用`data/tmp/local-access.json`；新成员密码在`data/tmp/account-permissions/demo-accounts.json`，与备份均位于Git忽略、限制访问的目录，不写入交付证据。服务保持运行，新增示例不启动定时，原小时计划继续运行。独占测试容器及其恢复库已按名称与所有权标记核验后清理，原本地数据库和8000/5173服务保留，见[test-cleanup.json](test-cleanup.json)。

更新后的Skill包：`data/tmp/account-skill-release/AutoJobs-MCP-Skill-2.0.0.zip`，17955字节，SHA256 `d3f0d049282b758c930e98aab5dd317de809a4d21b90bde61629c3fe0b025e67`。使用说明见[账号与令牌](../../runbooks/accounts-and-tokens.md)、[本地验收](../../runbooks/v2.0-local-acceptance.md)。本轮未增加第三方依赖，沿用现有锁定版本及原许可记录。

**Codex自检通过不等于开发自测确认、人工代码评审、CI验证或发布审批通过。**
