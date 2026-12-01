# 账号与任务权限：前端实施和验证记录

日期：2026-12-01。执行者：`/root/v2_account_ui`。模式：全过程开发。等级：按主线 L3 权限变更执行；本工作包负责 Vue 界面、响应解析、请求封装及组件测试，不负责后端授权裁决、数据库迁移或生产部署。

本文是该工作包**实际工具执行输出的转录与归纳**。当时没有将前端终端完整输出另存为日志文件，本文不是重新执行结果，也不冒充原始日志。按照主线要求，仅补本记录，没有修改源码或重复执行已通过测试。

## 一、任务闭环与变更范围

实施时基准：`codex/v2.0`，HEAD 为 `b75e99f44a8f02a2766ffa507a741e2ca8bb1aa2`，叠加前轮尚未提交的 2.0 MCP 实现。本工作包保留原修改，未执行 commit、push、部署或数据库写入。

后端账号与令牌契约已与账号工作包确认；任务归属字段和设备活动脱敏已与资源权限工作包确认。界面权限只用于提供正确操作入口，不能替代后端校验。

| 任务点 | 实现 | 验证场景与结果 |
| --- | --- | --- |
| 账号管理 | 新增账号列表、新建账号、角色/启停编辑和重置密码弹窗 | 默认普通成员、账号格式、密码长度和二次输入、确认提交、防重复、错误保留、卸载中止、密码清除；通过 |
| 身份和平台入口 | 解析真实 `admin/member` 角色，顶部显示角色，管理员才显示账号管理 | 两种角色菜单及传递给页面的管理能力一致；通过 |
| 个人令牌和只读范围 | 个人维护固定本人，管理员可创建平台管理员令牌，只读范围仅管理员可选全平台 | 普通成员没有平台选项，管理员个人令牌仍是本人范围，只读默认本人且可显式切换；通过 |
| 令牌归属说明 | 列表显示持有人/范围，创建提示绑定当前账号 | 严格解析范围和持有人，保留原一次性秘密、关闭清除、CSRF及撤销测试；通过 |
| 普通成员可用界面 | 隐藏设备配对/撤销和机器人管理；通知只请求发送记录 | 成员通知页面不调用渠道配置接口；设备忙碌但活动隐藏时显示占用，不误称空闲；通过 |
| 任务创建人 | 列表和详情展示创建账号；历史空归属显示“历史任务（管理员管理）” | 新字段、历史 null、畸形字段解析；通过 |
| 既有前端回归 | 保留全部原测试，补充必要权限 fixture | 原 141 项与新增 21 项最终全部通过，无跳过 |

新增文件：

- `apps/frontend/src/accountContracts.ts`
- `apps/frontend/src/components/AccountsPage.vue`
- `apps/frontend/src/components/AccountEditor.vue`
- `apps/frontend/src/components/PasswordResetDialog.vue`
- `apps/frontend/tests/account-management.test.ts`（14项）
- `apps/frontend/tests/account-permissions.test.ts`（7项）

修改文件：

- 身份及请求：`apps/frontend/src/App.vue`、`api.ts`、`contracts.ts`。
- MCP：`apps/frontend/src/mcpContracts.ts`、`components/McpAccessPage.vue`、`components/McpTokenEditor.vue`。
- 任务归属：`apps/frontend/src/platformContracts.ts`、`components/TasksPage.vue`、`components/TaskDetail.vue`。
- 平台操作入口：`apps/frontend/src/components/DeviceDashboard.vue`、`DeviceDetail.vue`、`NotificationsPage.vue`。
- 既有测试适配：`apps/frontend/tests/platform-fixtures.ts`、`mcp-access.test.ts`、`platform-components.test.ts`、`usability-components.test.ts`。
- 视觉测试合成任务字段适配：`apps/frontend/scripts/verify-browser.mjs`，仅补创建账号字段，未改变测试断言或场景。

`apps/frontend/package.json` 中的 2.0 版本号属于前轮改动，本工作包未修改它。没有写入后端、Skill、生产配置或本地 public 数据。

## 二、实际测试证据

执行环境为项目现有 Windows PowerShell、Node/pnpm、Vue/TypeScript/Vitest 工具链；依赖沿用锁文件，没有安装新库或升级依赖。组件测试使用合成 HTTP 边界，不连接本地或生产数据库；这不代表服务端数据隔离已经验证。

最终执行目录：`D:\codex\autojobs`。以下为实际命令，均完成且退出码为 **0**：

```powershell
pnpm --dir apps/frontend typecheck
pnpm --dir apps/frontend test
$env:VITE_BASE_PATH='/autojobs/'
pnpm --dir apps/frontend build
node --check apps/frontend/scripts/verify-browser.mjs
```

其中环境变量赋值用于该构建进程，前端构建基路径为 `/autojobs/`。类型检查执行 `vue-tsc --noEmit`；构建命令自身也再次包含类型检查。

最终测试输出关键内容（工具输出转录）：

```text
RUN v5.1.1 D:/codex/autojobs/apps/frontend

Test Files  14 passed (14)
     Tests  162 passed (162)
  Start at  09:57:43
  Duration  2.04s
```

最终结果：**162通过、0失败、0跳过，14个测试文件通过**。新增21项为账号管理14项、账号权限7项；原141项保留。不要将多次复验相加计算测试数量。

最终构建输出关键内容（工具输出转录）：

```text
$ vue-tsc --noEmit && vite build
vite v8.3.8 building client environment for production...
78 modules transformed.
dist/index.html                   0.47 kB
dist/assets/index-p09onqIM.css   15.93 kB
dist/assets/index-VkDrwSWs.js   178.86 kB
built in 287ms
```

上述资源名是本工作包最后一次构建的产物标识，不声称后续其他工作包不会重新构建。

另外实际执行过：

```powershell
git diff --check -- apps/frontend
```

退出0，没有空白错误；Git提示部分文件在后续操作时会转换行尾，该提示不属于测试失败。未使用 `git diff --stat` 的已跟踪文件计数冒充新增未跟踪文件的完整清单。

### 首轮失败及复验

| 发现 | 原因与修复 | 实际复验 |
| --- | --- | --- |
| 原141项中2项通知组件测试失败，139通过 | 成员默认不显示机器人操作。原管理员测试没有显式传入管理能力；给这两个管理员 fixture 增加 `canManage: true`，不改变原业务断言 | 最终162项全部通过 |
| 新增测试后162项中1项失败，161通过 | 自停用防护测试对 disabled select 调用 setValue，浏览器测试工具不会触发 change，因此状态未改变而提交了不变配置 | 测试先显式解除 DOM disabled，再模拟篡改后提交，保留“不得调用更新API”的原断言；最终通过 |
| 最后调整令牌文案 | 将“名称 / 使用者”改成“名称 / 用途”，说明令牌操作归当前账号；MCP内不能管理令牌与网页管理区分清楚 | 调整后重新完成上述最终 typecheck、162项测试和构建 |

没有删除失败测试、降低断言、跳过用例或绕过后端权限。原视觉验证脚本本轮仅做 `node --check` 语法验证，**未执行其浏览器场景**；它的根路径静态服务与本次 `/autojobs/` 构建不匹配，真实 HTTPS 浏览器集成由主线独立执行，不能在本文提前标为通过。

## 三、问题风险和验证边界

- 本工作包最终无未关闭 P0/P1。界面已覆盖加载、空、正常、提交中、成功、失败和无管理入口；写入后使用原 `usePolling.replace` 取消过时响应，操作通过原 `useAction` 串行及卸载中止。
- 令牌、初始密码和重置密码仅保存在弹窗内存，不写浏览器持久存储；成功或关闭/卸载后清除。服务错误只用固定错误码映射，不能直接显示含输入原文的错误响应。
- 前端隐藏菜单不是安全边界；越权访问、角色变更并发、令牌撤销、归属查询、迁移及历史数据恢复的实际裁决与测试由后端及主线负责。
- 组件测试模拟 HTTP 返回；未在本工作包执行真实后端、数据库迁移、物理执行端、钉钉发送或生产部署。
- 已向主线交接旧浏览器测试的两个文案变化：“名称 / 用途”“个人维护”；主线拥有 `tests/integration/mcp_browser.cjs`，本工作包未直接修改该文件。

## 四、质量状态

| 状态项 | 本工作包结论 |
| --- | --- |
| Codex开发完成 | 前端范围完成；主线整合与真实集成结果另行记录 |
| 测试计划/用例已生成 | 已按上述任务点生成21项新增用例，并保留原回归 |
| 自动化测试已执行 | 162项通过，类型检查、构建、语法及差异检查通过 |
| 人工验证已执行 | 未执行，不以组件自动化冒充用户验收 |
| 剩余未验证项 | 真实浏览器/API集成、后端安全、迁移恢复、真实业务与生产 |
| 独立复核通过 | 本文供独立复核使用，不由实施者自行宣布独立复核通过 |
| CI通过 | 未执行/未验证 |
| 开发最终确认 | 待主线整合及用户最终确认 |
| 人工代码评审通过 | 未执行/未验证 |
| 允许发布 | 本工作包不构成生产发布批准 |

前端工作包 AI 自检：**有条件通过**，条件为主线完成真实集成及独立权限复核。

**Codex自检通过不等于开发自测确认、人工代码评审、CI验证或发布审批通过。**
