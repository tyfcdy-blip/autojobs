# 文档阅读、品牌与分页独立复核

## 范围与基准

2026-12-03；模式：独立审查；等级：L2（前端公共分页、多调用方及文档解析安全边界）。分支 `codex/v2.1.1`，HEAD `14016de7e0f174d8421d15eeb67db775c374aa0f`，审查本轮未提交工作区。审查者未修改实现、既有测试、dist、账号或数据库；只写本报告及独占 `data/tmp/reading-review/` 中的合成复核用例。并行作者分别修改DocumentCenter及分页；发现问题先报告主线，再对修复独立复验。

复核目标：二级页签/全部13项资源可达；Markdown安全语义、目录定位、全文/代码复制、下载及正文完整性；本地Logo/favicon、真实版本及开发者；8类分页的10/20/50实际API参数、回首页、筛选/轮询/边界与默认参数兼容。未访问生产、真实用户、外部通知或数据库。后端仅只读核实分页 `1..100` 上限。

## 文档阅读检查

|检查项|证据位置与判断|
|---|---|
|分类/下载兼容|`documentReading.ts:3` 四页签，documentTab对13条清单均有归属；`DocumentCenter.vue` 分类目录/检索与下载链接齐全；ZIP由canReadDocument拒读并显示资源卡。当前13份文件大小/SHA独立核验一致。|
|渲染安全|`markdownDocument.ts` 仅marked.lexer；`DocumentReader.vue:43` 使用Vue h/VNode字符串，无v-html/innerHTML。HTML与未知token仅文本；图片渲染为描述，不创建img。链接仅显式http(s)，拒绝空白/控制字符/反斜线/凭据及危险协议，外链带noopener noreferrer。相关恶意合成输入测试通过。|
|正文完整性/失败|`documentReading.ts:21` 512KiB上限，拒绝非文本，流读取真实字节计数/清单大小/SHA256/UTF-8致命解码；redirect:error、no-store、12秒超时及外部取消。`DocumentCenter.vue:37` 与49的独立generation/abort保护目录和正文，切换清空旧内容/错误，旧响应不覆盖新文档，失败保留重试及下载。未证明恶意超大catalog资源的网络流控；本轮未改既有清单解析边界。|
|标题/目录|首个非空token为h1时才隐藏重复首标题，保留后续h1；heading ID带固定前缀、Unicode slug、全局去重后缀，目录与节点共用Map。复核发现滚动高亮漏h1/h4..h6，修复后依据outline IDs选择标题，独立坐标测试通过。|
|复制|全文写入已验证source，纯文本/代码面板使用文本节点；代码按marked代码token内容复制、不经HTML实体解码；纯文本保留CRLF和首尾换行。剪贴板不可用/拒绝有反馈，块级复制有pending及revision隔离；全文结果有generation隔离。实际剪贴板权限及浏览器端到端结果另由主线报告。|

## 品牌检查

`App.vue` 从 `../package.json` 导入版本，当前2.1.1；开发者文本精确为`@iexi`。LoginPage、会话页和sidebar复用BrandLockup。`BrandLockup.vue` 当前使用`${import.meta.env.BASE_URL}brand/favicon-192.png`，不再为36px图标加载508KB原图。index.html两个favicon当前使用`/brand/...`源路径交由Vite自动添加base；本审查核对最终dist/index.html为单次`/autojobs/brand/...`。初次子路径E2E由主线发现`%BASE_URL%`被重复加前缀，主线已修复并通过最终浏览器及Nginx头部断言。PNG签名与实际尺寸独立检查：1254×1254原图508802字节、192×192派生18056字节、32×32派生1530字节。已有brand-sidebar.png经本审查者目视核对，Logo、侧栏版本及开发者可见；该截图由品牌作者生成，不冒称独立浏览器执行。

## 分页检查

`usePagination.ts` 仅接受10/20/50，更改时同步将page设为1，实例独立。`api.ts` 8个列表方法在末尾增加可选pageSize并保持默认20；tasks保留schedule参数位置，runs保留filters位置。

实际调用方逐一检查：AccountsPage、ApiAccessPage、McpAccessPage、TasksPage（任务/环境/定时复用）、RunsPage、NotificationsPage、DeviceDashboard（设备/总览）、TaskDetail版本。均将pageSize加入usePolling依赖并传入API，响应page_size参与页数显示。TaskEditor分页加载设备、ApiTokenEditor全页加载任务仍省略新参数，默认20的兼容行为保留。后端routes/operation_routes/account_routes/api_token_routes/mcp_token_routes均允许page_size至100，10/20/50无上限冲突。

usePolling取消源变化的旧请求并检查aborted，保留轮询pending与卸载清理；筛选变化回第一页的既有行为保留。首次发现缩水越界页“上一页”无响应，作者已将目标限制到有效范围。该修复采用用户点击后回有效页，不自动发额外后台跳页；在变更总数后点击前仍可能短暂显示4/1页，这是当前设计与既有状态模型的限制，恢复路径可用。

## 问题与关闭证据

|编号/等级|具体问题/影响|定位与独立证据|状态|
|---|---|---|---|
|IR-01 / P2|当前第4页，total61缩水为1/0，新增changePage范围校验拒绝上一页目标3，按钮启用但无事件，列表困在越界页。旧组件可回退。|PagePagination.vue changePage（原11-12行）；独占临时测试从61设到1确认未emit、显示4/1，1用例通过证明缺陷现象。|已关闭。作者clamp目标1..pages；独立修后total1及0两项均emit change(1)；作者另补AccountsPage真实API/usePolling双击仅单请求4项回归，本审查者运行全量覆盖。|
|IR-02 / P2|TOC包含所有heading但滚动定位仅查询h2/h3，后续h1/h4..6高亮不跟随。|DocumentCenter.vue updatePosition原h2/h3 selector；本审查先以源码报告，主线修为document-reader内outline IDs。|已关闭。独立合成h2/h4/后续h1，模拟两组实际元素top，scroll后分别高亮B/C，通过。|

无未关闭P0/P1；本轮发现的两项P2均由实施作者修复并经独立验证。未发现需扩大范围改权限、数据库、公共协议或生产配置的问题。

## 本审查者直接执行证据

环境：Win11/PowerShell，本仓库前端既有pnpm环境、Vitest/jsdom；合成session/文档/API数据，未连接真实后端。以下命令在仓库根目录执行（注明目录的除外）：

|命令/检查|退出码|结果|
|---|---:|---|
|`pnpm exec vitest run tests/document-reader.test.ts tests/pagination.test.ts tests/document-center.test.ts`（apps/frontend）|0|修前3文件40通过，0失败/跳过|
|`pnpm exec vitest run`（apps/frontend）|0|修前20文件234通过，0失败/跳过；说明原测试未覆盖本审查发现的两项边界|
|`pnpm --dir apps/frontend exec vitest run --config ../../data/tmp/reading-review/vite.config.mts`（首次修正前）|1|临时配置将vitest别名解析到CommonJS入口，0测试执行；仅审查工具配置问题，改为ESM入口后重跑|
|同上（缺陷现象复现）|0|1文件1通过，断言IR-01缺陷现象，不冒称功能通过|
|同上（修复验收，10:57:41）|0|1文件3通过，0失败/跳过：IR-01两项、IR-02一项|
|`pnpm --dir apps/frontend exec vitest run`（10:57:43）|0|最终独立执行20文件238通过，0失败/跳过|
|`pnpm --dir apps/frontend exec vue-tsc --noEmit`|0|修前/修后均通过，无用例计数|
|Python标准库读取catalog及13资源的size/SHA256、3个PNG签名/尺寸|0|13/13清单完整性一致；PNG尺寸如品牌检查|
|`git diff --check`|0|通过，仅LF/CRLF工作区提示|

本审查未启动额外服务器，未占用5187/5189/5173，未运行覆盖dist的构建。早期只读PowerShell命令含不支持的花括号路径展开而解析失败，改为目录rg；读取不存在vitest.config/test-plan文件后改查真实vite.config/plan.md，不涉及产品失败。

## 作者提供的证据与验证边界

已阅读 `pagination-report.md` 修后补充：专项15、相关回归107、typecheck及Edge分页E2E1通过，均为分页作者执行；本审查独立执行238全量及私有3用例的结果单列于上。品牌报告的浏览器/截图与41测试为品牌作者证据。最终主线证据已到位，已只读核对下表；主线命令及退出码由实施者提供，不冒称本审查亲自执行。

|主线提供/本审查核对|结果与边界|
|---|---|
|`pnpm --dir apps/frontend build`，`VITE_BASE_PATH=/autojobs/`，主线退出0|主线记录102模块；本审查读取真实dist/index.html，JS为index-DimO7gsC.js、CSS为index-8YyCQ8QF.css，favicon均单次prefix。未重跑覆盖dist。|
|`browser-prefix.json`、`e2e/document-center.spec.ts`及`e2e/pagination.spec.ts`|JSON最终expected4、unexpected0、skipped0、flaky0、errors空；主线声明实际msedge执行。用例覆盖13资源在线/下载、复制/TOC/错误重试、任务Markdown及8导航分页含390px布局。剪贴板比对只归一CRLF/LF，其余字符严格比较；与Windows系统换行行为一致。|
|`static-site.json`|主线本地Nginx1.31.1生产location子路径核验13下载、3品牌PNG、许可证页面与HTML前缀，all_hashes_match=true、临时容器已移除；本审查只读核对记录，未独立再起服务。|
|`distribution-tests.xml`|实际XML tests65、failures0、errors0、skipped0，与主线退出0陈述一致。主线另报Python28通过，本审查未独立重跑。|
|`artifacts.json`及dist|最终本审查逐项核对21项size/SHA均与dist相符，实际文件集合与登记集合严格相等、无漏项（退出0）。|
|`marked-notice.html`|本审查用Python取pre解码HTML实体，与当前安装marked18.4.0 LICENSE全文严格相等（退出0），包含上游MIT及Markdown声明；未生成或删减许可证。|

本次未独立执行真实浏览器复制/下载/焦点/窄屏操作（已核对主线真实Edge证据）、后端集成、生产、TLS、CI、人工审美验收、真实账号权限、通知与长期性能测试。低层安全结论来自源码与合成DOM测试，不代表生产安全认证。无数据库改动，数据恢复门禁不适用；回滚为本轮前端源码/资产恢复并重构建，未实际执行发布或回滚。

## 质量状态

独立审查范围结论：**通过**，发现的两项P2已关闭，主线完整浏览器、子路径构建及本地Nginx静态资料门禁证据已核对。源码/用例/覆盖与直接执行证据复核完成；本报告为本地实现的AI审查通过，不授予生产发布权限。生产/CI/人工验收仍按各自门禁。

|质量项|状态|
|---|---|
|Codex开发完成|由主线确认；本审查无实现写入|
|测试计划/用例已生成|已核对plan及现有用例，独立补充3项复验|
|自动化测试已执行|是，本审查20文件238及独立3项通过|
|人工验证已执行|否；截图目视复核不等同用户验收|
|剩余未验证项|真实后端/生产/TLS/CI/人工验收及长期性能；浏览器由主线执行并已核对|
|独立复核通过|本地实现、用例与证据范围通过，两项P2关闭|
|CI通过|未执行|
|开发最终确认|未执行|
|人工代码评审通过|未执行；本报告为独立AI复核|
|允许发布|未授权；待主线门禁与用户验收|

Codex自检通过不等于开发自测确认、人工代码评审、CI验证或发布审批通过。

## 冻结记录

2026-12-03最终证据收齐后冻结。本审查只读核对最终 `artifacts.json`：21条登记与dist实际21文件集合完全相同、全部size/SHA256一致；新增marked-notice.html已登记。浏览器4项与分发65项JSON/XML证据、子路径构建HTML及许可证全文已核对。独立执行的238项前端测试、3项补充复验与typecheck结论保持，未发现需重开的问题。独立AI审查结论：本地实现范围通过。允许发布仍为未授权，开发最终确认、人工代码评审、CI与发布审批不由本报告替代。
