# 任务 API 文档与界面使用优化交付记录

## 一、任务闭环

- 模式：全过程开发；L2，涉及公共分页、全局页面布局、多处任务入口与既有令牌管理组件。
- 基准：`codex/v2.1.1`，`e3c3141f93767925031ea19caf8c76c6079e0a23`，开工工作区干净；继续维护 2.1.1。
- 本轮仅修改前端、用户文档及 Skill 内的下载指引；无后端接口、数据库、依赖或权限规则变更，无真实账号和生产配置变更。未 commit、push 或部署。
- 实施计划、数据与用例矩阵见 [plan.md](plan.md)。

| 需求/工作包 | 实现位置 | 用例/实际结果 | 状态 |
| --- | --- | --- | --- |
| U1 任务内 API 文档 | TasksPage、TaskDetail、TaskApiDocumentDialog、taskApiAccess、ApiTokenEditor、App | T1/T2：组件7例、API文档原8例、Edge管理员/成员2例；已有授权不写回，新建固定单任务，异主管理员需显式平台范围；文档无秘密及默认参数 | 代码与隔离测试完成 |
| U2 紧凑页头 | style.css、documentCenter.css | T3：主内容页头20px标题与工具栏，说明保留可访问性；真实浏览器桌面/窄屏验证 | 完成 |
| U3 自动校验 | documentReading、DocumentCenter；用户安装指南及Skill connection引用 | T5：组件12例包含损坏/长度/超限/失败/取消/重试，Edge错误包零下载、正常包才保存 | 完成 |
| U4 默认10与防重叠 | usePagination、PagePagination、platform.css | T4：分页15例、Edge8类列表；320/390/768/1024/1440宽度无选择框与上一页交叠 | 完成 |
| U1–U4 回归 | 本轮测试及静态发行核对 | T6：全文复制/章节/资料浏览、原API令牌流程、前缀路由、发行摘要 | 完成已列范围 |

原校验工件留在发布清单和离线发行包内部，以兼容旧产物及构建核对；不在用户目录展示，也不要求用户下载。可见资料12项，内部13个登记工件加catalog共14文件。下载校验用于完整性核对，不能替代HTTPS来源认证。令牌权限始终由既有后端决定，文档为当前配置快照，不能当作实时授权证明。

## 二、测试证据

环境：本机Windows、项目锁定的Node/pnpm/Python3.12依赖、已安装Edge；API浏览器边界使用可重复合成账号/任务/令牌，静态资料使用真实构建文件。未使用生产数据、钉钉或业务执行电脑。

以下命令从仓库根目录执行，全部退出码0；计数仅列主线唯一用例，不重复累加专项和独立复核：**249前端 + 28 Python文档 + 65发行集成 + 7 Edge = 349例，0失败、0跳过**。

| 命令 | 实际结果 |
| --- | --- |
| `pnpm --dir apps/frontend typecheck` | 通过 |
| `pnpm --dir apps/frontend test` | 21文件，249/249 |
| `$env:PYTHONUTF8='1'; python -m unittest discover -s tests/unit -p 'test_*document*.py' -v` | 28/28；Skill指引更新后以`-q`复验28/28 |
| `$env:PYTHONUTF8='1'; uv run --project apps/backend --frozen pytest tests/integration/test_server_bundle.py tests/integration/test_mcp_bundle.py -q --junitxml=docs/delivery/2026-12-03-task-docs-usability/distribution-tests.xml` | 65/65；Skill指引更新后另复验test_mcp_bundle.py 37/37 |
| `$env:PYTHONUTF8='1'; $env:AUTOJOBS_E2E_BROWSER_CHANNEL='msedge'; $env:AUTOJOBS_E2E_PORT='5187'; $env:VITE_BASE_PATH='/autojobs/'; pnpm --dir apps/frontend test:e2e -- document-center.spec.ts pagination.spec.ts task-api-entry.spec.ts` | 7/7，38.4秒 |
| `$env:PYTHONUTF8='1'; $env:VITE_BASE_PATH='/autojobs/'; pnpm --dir apps/frontend build` | 通过，106模块 |
| `python scripts/build_document_center.py --check` | 14个工件一致 |
| `python tests/integration/verify_document_site.py --evidence-dir docs/delivery/2026-12-03-task-docs-usability` | 实际Nginx1.31.1独占容器，13个内部资料、3个品牌PNG及许可页摘要一致，子路径正确，临时容器已清理 |
| `python scripts/check_project.py` | 模板检查通过，不代替业务测试 |
| `git -c core.safecrlf=false diff --check` | 通过 |

证据：`distribution-tests.xml`、`static-site.json`、`screenshots/document-center-desktop-prefix.png`、`pagination-1440.png`、`pagination-390.png`。截图均为合成数据。另由独立复核执行类型检查、249例单测及Edge5195下3例任务入口/分页测试，均通过；不重复计数。

## 三、问题与风险

- P2已修复：分页选择框继承表单`width:100%`，侵占上一页按钮。条数选择与翻页分组，固定组内尺寸，空间不足换行；五种宽度以实际元素边界断言并复验。
- 测试编译缺陷已修复：新增用例对`get()`结果调用不支持的`exists()`，改用`find()`；类型检查、组件及整体回归通过。
- 未发现未关闭P0/P1。独立只读复核未发现当前代码P0/P1/P2。
- **本地完整联调未完成**：只读探测当前前端5173 HTTP200；通过其代理`/api/auth/session`返回401，`/api/api-tokens`返回404，说明正在使用的旧后端未提供新令牌入口。未擅自替换运行后端、迁移已有本地数据库或变更admin账号。新功能的浏览器API测试是合成边界，不能称作当前本地后端联通。
- 未验证真实服务器HTTPS、最新后端/执行端的完整运行链路、生产发布、CI、人工验收。本轮不涉及金融、库存、订单写入或服务端并发修改；对应专项门禁不适用。XSS沿用安全Markdown渲染，令牌不进下载内容或截图。
- 回滚仅需撤回本轮前端/文档并重建资料；不需要服务端数据回滚。生产是否可发布不由本记录批准，需完成实际环境联调、CI及用户确认。

## 四、质量状态

| 项目 | 状态 |
| --- | --- |
| Codex开发完成 | 是，本轮代码与文档范围 |
| 测试计划/用例已生成 | 是 |
| 自动化测试已执行 | 是，349例主线唯一用例通过 |
| 人工验证已执行 | 未执行；AI浏览器自动测试与图片检查不算人工验收 |
| 剩余未验证项 | 当前本地最新后端联调、真实执行链路、生产HTTPS及升级 |
| 独立复核通过 | 是，另一agent独立只读复核与复验；不等于人工评审 |
| CI通过 | 未执行 |
| 开发最终确认 | 待用户确认 |
| 人工代码评审通过 | 未执行 |
| 允许发布 | 尚未确认，不代表生产发布批准 |

AI自检结论：**有条件通过**。代码与列明测试通过，真实本地后端与生产联调仍待完成。下一门禁为本地后端同步后的联调及用户验收，再进入CI/发布流程。

**Codex自检通过不等于开发自测确认、人工代码评审、CI验证或发布审批通过。**
