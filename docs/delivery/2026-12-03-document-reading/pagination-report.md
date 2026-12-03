# 全局分页变更记录

模式：全过程开发。等级：L2（公共分页组件、多页面调用与API参数联动）。基准：14016de。

## 实施与测试追踪计划

|任务|实现范围|验收用例|
|---|---|---|
|P1 条数选择及边界|PagePagination、usePagination|10/20/50、加载禁用、非法值、首页末页、空数据|
|P2 请求一致性|api.ts、8类分页页面|第2页切50回第1页、实际page_size、响应总页数|
|P3 筛选保留与兼容|任务/运行筛选、默认可选末参|筛选不变、旧调用20、内部全量加载保持原语义|
|P4 回归|专项组件与API测试、全量typecheck/测试|合成HTTP数据，不访问真实系统|

后端API_CONTRACT与routes/account_routes/api_token_routes/mcp_token_routes已确认page_size默认20、最大100，无需修改后端。只改前端分页范围；保留其他worker修改。权限/数据库/生产操作不适用；真实业务、CI、人工验收未验证。

## 任务闭环

规则版本1.0.0；模式全过程开发；L2。本工作包不写后端、数据库、权限、品牌或文档阅读实现；未commit/push。

|任务|实现与用例|实际结果|状态|
|---|---|---|---|
|P1|PagePagination.vue、usePagination.ts；pagination.test.ts共享边界2项|10/20/50、非法值、实例隔离、首页末页、空列表、pending禁用均通过|完成|
|P2|api.ts与8类页面；参数化组件测试8项|第2页切50只发1次page=1&page_size=50；响应61条显示2页；再切10空列表显示1页|完成|
|P3|TasksPage、RunsPage及默认末参|任务paused及运行task_id/state/operation/source均保留；初始20；未修改ApiTokenEditor内部逐页加载|完成|
|P4|专项加载测试1项、相关回归103项、真实浏览器1项|类型检查、生产构建及影响范围回归通过；全量文档旧用例2项待主线更新|分页完成、全量集成待主线|

变更文件（均在apps/frontend内）：
- src/api.ts：8个分页API增加可选末参pageSize=20，不改变已有调用参数次序。
- src/usePagination.ts：每实例默认20，条数校验，切换回第1页，无隐藏全局状态。
- src/components/PagePagination.vue：10/20/50条数选择、加载禁用及页码范围防护。
- src/components/AccountsPage.vue、ApiAccessPage.vue、McpAccessPage.vue、NotificationsPage.vue：条数参与查询依赖与API参数。
- src/components/TasksPage.vue、RunsPage.vue、TaskDetail.vue：任务/环境/定时、运行及版本分页接入，原筛选保留。
- src/components/DeviceDashboard.vue：替换原自有分页为公共组件，保留心跳提示，覆盖总览及执行电脑。
- tests/pagination.test.ts：11项新增自动化测试。
- e2e/pagination.spec.ts：1项真实浏览器测试（8个导航列表；版本由组件专项覆盖）。
- 本报告。

## 测试证据

环境：本机Windows，项目既有pnpm/Vue/Vitest/Playwright工具链，Edge浏览器；测试数据全部为合成HTTP边界，不连接真实账号、外部业务或数据库。前端渲染、usePolling、API请求构造和响应解析为真实实现；HTTP由测试返回合成响应。没有测后端SQL分页性能或真实网络环境。

|完整命令（仓库根目录）|退出码|通过/失败/跳过|结果|
|---|---:|---|---|
|pnpm --dir apps/frontend exec vitest run tests/pagination.test.ts|0|11/0/0|通过|
|pnpm --dir apps/frontend typecheck|0|无用例计数|通过；首次因主线DocumentCenter暂缺出现2处TS2307，主线恢复后复验通过|
|pnpm --dir apps/frontend build|0|无用例计数|vue-tsc与Vite生产构建通过|
|pnpm --dir apps/frontend test|1|228/2/0，20文件|唯一失败tests/document-center.test.ts旧下载数量断言2项，主线负责更新；其余19文件通过|
|pnpm --dir apps/frontend exec vitest run tests/pagination.test.ts tests/platform-api.test.ts tests/platform-components.test.ts tests/api-access.test.ts tests/mcp-access.test.ts tests/account-management.test.ts tests/notifications-v201.test.ts tests/schedules-v11.test.ts tests/polling.test.ts|0|103/0/0，9文件|分页及影响范围回归通过|
|$env:AUTOJOBS_E2E_PORT='5189'; $env:AUTOJOBS_E2E_BROWSER_CHANNEL='msedge'; pnpm --dir apps/frontend exec playwright test e2e/pagination.spec.ts|0|1/0/0|通过；8个导航列表，任务/运行筛选、空列表、真实DOM和请求参数|
|git diff --check -- apps/frontend/src/api.ts apps/frontend/src/components/AccountsPage.vue apps/frontend/src/components/ApiAccessPage.vue apps/frontend/src/components/DeviceDashboard.vue apps/frontend/src/components/McpAccessPage.vue apps/frontend/src/components/NotificationsPage.vue apps/frontend/src/components/PagePagination.vue apps/frontend/src/components/RunsPage.vue apps/frontend/src/components/TaskDetail.vue apps/frontend/src/components/TasksPage.vue|0|无用例计数|通过|

失败与复验：默认Chromium E2E首次无法启动（本机未安装Playwright配套Chromium），使用现有msedge解决；Edge首次执行到通知页时测试夹具channels错误返回数组，真实解析器按契约拒绝，已把夹具改为{items: []}后原用例全部通过；没有降低断言或绕过解析器。前两次全量执行还遇到主线DocumentCenter暂缺，未将此失败当作通过。

## 问题与风险

分页范围未发现未关闭P0/P1。全量文档中心2条旧断言在本报告时仍失败，明确属于主线集成门禁，不代表分页回归失败。原内部全量读取保留默认20；页面卸载后条数恢复20，未要求持久化记忆。加载查询变化会按已有usePolling清空旧数据，等待时分页组件暂不显示，避免重复提交；自动刷新保留组件时由pending禁用。

真实服务接口联调、大数据性能、真实业务、CI、开发最终确认、人工代码评审与发布审批未验证。此任务未改权限、数据写入、数据库或后端；安全/并发/事务专项无新增触发点。回滚只需恢复上述前端分页源码和测试后重新构建，不涉及数据恢复。发布与Git同步由主线完成，本工作包不发布。

## 质量状态

|项|状态|
|---|---|
|Codex开发完成|是，分页范围冻结|
|测试计划/用例已生成|是，见计划表与专项测试|
|自动化测试已执行|是，11专项、103相关回归、1真实浏览器、typecheck/build|
|人工验证已执行|否|
|剩余未验证项|真实服务/性能、全量文档中心集成、CI、最终人工确认|
|独立复核通过|未验证；已请求主线安排独立复核|
|CI通过|未执行|
|开发最终确认|待用户|
|人工代码评审通过|未执行|
|允许发布|未授权，等待主线全量门禁|

AI自检结论：分页范围有条件通过；不将主线全量测试失败计为整体通过。下一门禁：主线独立复核、全量集成回归、开发自测确认。

Codex自检通过不等于开发自测确认、人工代码评审、CI验证或发布审批通过。

## 独立复核反馈与缩水回退复验（10:56补充）

主线独立复核发现P2：总数因轮询/外部删除缩水时，若当前第4页但末页仅1页，原新增范围校验会拒绝上一页的目标3，导致停留越界页。已局部修复PagePagination.changePage：pending仍拒绝，按钮目标页按1..pages裁定有效页，再仅对与当前页不同的目标发一次change。不自动触发后台跳页；用户上一页即可恢复。

新增4项真实组件回归（原断言未改弱）：
- 公共分页组件当前第4页，总数分别缩至1和0，上一页发change(1)，pending及恢复首页后无重复change。
- AccountsPage真实API/usePolling/公共分页链路，先连续翻到第4页，刷新收到total=1或0，连续点击上一页只新增一次page=1&page_size=20请求，响应后显示第1/1页；保留条数且不困在越界页。

|复验完整命令（仓库根目录）|退出码|通过/失败/跳过|
|---|---:|---|
|pnpm --dir apps/frontend exec vitest run tests/pagination.test.ts|0|15/0/0|
|pnpm --dir apps/frontend typecheck|0|无用例计数|
|pnpm --dir apps/frontend exec vitest run tests/pagination.test.ts tests/platform-api.test.ts tests/platform-components.test.ts tests/api-access.test.ts tests/mcp-access.test.ts tests/account-management.test.ts tests/notifications-v201.test.ts tests/schedules-v11.test.ts tests/polling.test.ts|0|107/0/0，9文件|
|git diff --check -- apps/frontend/src/components/PagePagination.vue|0|无用例计数|
|$env:AUTOJOBS_E2E_PORT='5189'; $env:AUTOJOBS_E2E_BROWSER_CHANNEL='msedge'; pnpm --dir apps/frontend exec playwright test e2e/pagination.spec.ts|0|1/0/0|

本次仅改PagePagination.vue、tests/pagination.test.ts及本报告。P2已修复并复验，待主线独立复核确认后关闭；独立复核状态由“未执行”更新为“已发现P2并修复，最终复核待主线确认”。专项最新计数15、相关回归107、E2E1，分页范围再次冻结。上方首次执行的全量集成失败为当时状态，当前全量结果由主线统一记录。
