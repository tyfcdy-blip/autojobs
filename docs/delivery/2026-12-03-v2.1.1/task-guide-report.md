# 2.1.1 任务接入文档工作包

## 任务闭环

- 模式：全过程开发；等级：L2（Vue 公共令牌编辑界面与文档下载联动）。仅新增文档生成和读取现有任务的 UI 行为，不修改鉴权、运行接口或数据库。
- 起点：主线指定 Git `b0dd55c`；当前工作区同时存在主线和另一工作包的修改，本工作包未回退或修改他人内容。
- 写入范围：`apps/frontend/src/taskApiGuide.ts`、`apps/frontend/src/components/ApiAccessPage.vue`、`apps/frontend/src/components/ApiTokenEditor.vue`、`apps/frontend/tests/task-api-guide.test.ts` 与本报告。
- 依赖：共享唯一示例源 `docs/user/api-client.py`，由另一工作包负责；Vite 精确公开该文件及其 `?raw` ID，由主线负责。未新增依赖。

|需求/工作包|实现|用例及结果|
|---|---|---|
|通用用户文档入口|ApiAccessPage 发出 openDocuments，由主线 App 接入|专项组件用例验证事件，已通过；真实导航由主线集成验证|
|创建/编辑选择任务后一键下载|ApiTokenEditor 每项任务按钮；不要求保存|专项组件用例覆盖未选择禁用、选择下载、失败提示、不保存，已通过|
|签发后及既有令牌可下载|签发成功继续展示所选任务；列表独立只读文档窗口|专项组件用例覆盖签发后、撤销、只读和不调用 update，已通过|
|不扩权且正确读取任务|复用现有全分页加载、防漂移/重复/超限、scope/owner 筛选；只读模式还限制 allowed_task_ids|专项测试与 api-access 既有分页/范围回归均通过|
|安全任务快照和真实契约|taskApiGuide 仅挑选任务名/ID、参数 name/kind；全部 value 重新生成安全值|7种参数类型、敏感默认值/设备/解释器排除，已通过|
|HTTPS 和部署前缀|复用 validateBasePath，按当前 origin 保留 host/port 并使用 HTTPS；说明需实际 HTTPS 服务|根路径、子路径、拒绝站外路径，已通过|
|下载资源与失败处理|Blob/临时 a；finally 移除元素、延迟释放对象 URL；UI 提示下载请求和失败|成功/点击异常资源释放，已通过|

编码前计划：先核对 `open_routes.py`、`open_api.py`、`RunInput`、`runs.py` 与前端 `Parameter` 契约；再新增纯生成函数、复用现有编辑器；最后执行专项、既有回归、类型检查和差异检查。对应计划全部完成。独立复核、全量构建和真实浏览器验证交由主线继续。

## 测试证据

环境：Win11 PowerShell，前端现有 pnpm/Vite/Vitest/jsdom 体系；仅合成任务、令牌记录和无秘密的参数，不访问真实外部系统。API 为组件边界替身；文档生成、参数示范、分页加载、下载生命周期与 UI 行为执行真实实现。jsdom 点击无法证明操作系统文件落盘。

|命令（工作目录 apps/frontend）|实际结果|退出码|
|---|---|---|
|`pnpm exec vitest run tests/task-api-guide.test.ts tests/api-access.test.ts`（首次）|2 suites 失败，0测试执行；Vite Denied ID：共享 `.py?raw` 超出允许路径|1|
|同上（仅精确允许 `.py` 后）|2 suites 失败，0测试执行；Vite 同时检查完整含查询 ID，仍拒绝 `.py?raw`|1|
|同上（主线补精确 `.py?raw` 后最终复验，09:56:20 本机日志时间）|2 suites通过；18通过、0失败、0跳过（新增7、既有11）|0|
|`pnpm run typecheck`|vue-tsc --noEmit 通过|0|

仓库根目录执行 `git diff --check -- apps/frontend/src/taskApiGuide.ts apps/frontend/src/components/ApiAccessPage.vue apps/frontend/src/components/ApiTokenEditor.vue apps/frontend/tests/task-api-guide.test.ts`：退出0。

首次执行将测试与 typecheck 放在同一 PowerShell 命令中，整体退出码被后者0覆盖；测试输出本身明确失败，不能将首次组合命令认定测试通过。最终测试以单独执行的退出0为准。

回归范围：令牌响应解析、原编辑保存/到期保留、个人/平台任务筛选、全分页与列表漂移/超限、失效白名单移除、签发失败重试、重复提交、撤销确认和运行来源兼容。数据库、并发执行、生产权限、安全部署及外部真实调用未改动，不以本组件测试代替对应专项。

## 问题风险

- 已关闭：Vite 开发/测试路径限制阻止唯一 Python 源嵌入。主线以精确路径及精确查询 ID 修复，未放开整个仓库；最终18项复验通过。
- 文档是下载时从已读取任务列表生成的参数配置快照，不锁定运行版本；下载不会保存授权。任务配置变化后应重新下载。
- 已撤销/过期令牌仍允许参考文档下载，但明确不能调用接口；只读令牌不提供 submit CLI 示例命令，并说明不能提交及只能查询本令牌历史运行。
- URL 使用当前站点 host/port 与 basepath 的 HTTPS 形式；真实 HTTPS 入口、证书和服务是否可用须由环境确认，文档已提示。不会宣称把 HTTP 改为 HTTPS 字符串即可获得服务。
- 未验证：真实浏览器下载落盘、不同浏览器下载策略、真实 HTTPS 接口、人工验收、CI、发布/升级。主线计划继续真实浏览器与整体验证。
- 未发现本范围未关闭 P0/P1。回滚可恢复这四个前端源/测试文件并移除主线事件集成，不涉及数据恢复。

## 质量状态

|项目|状态|
|---|---|
|Codex 开发完成|是，本工作包冻结|
|测试计划/用例生成|是，7项新增自动化与11项既有回归|
|自动化测试执行|是，18/18通过；typecheck通过|
|人工验证|未执行|
|剩余未验证项|真实浏览器落盘、真实 HTTPS、完整发布升级与人工验收|
|独立复核通过|待主线独立复核，不推测|
|CI通过|未验证|
|开发最终确认|未执行|
|人工代码评审通过|未执行|
|允许发布|本工作包不作发布审批|

AI 自检结论：有条件通过，关键组件与契约证据齐全，浏览器实际下载及主线集成证据尚待补齐。Codex 自检通过不等于开发自测确认、人工代码评审、CI 验证或发布审批通过。

## 独立审阅后修复与复验

主线发现并反馈 P2：任务名称虽然经过 JSON.stringify，但放在普通 Markdown 段落中仍可能被阅读器解析为原始 HTML。已将名称改为 `fence(JSON.stringify(task.name), 'json')`，围栏长度按内容中的最长反引号序列自适应，任务名称不能提前关闭代码块。

新增恶意名称测试：包含 `<img onerror>`、`</code><script>`、换行以及三/四反引号；断言实际生成的完整 JSON 名称只出现在五反引号 JSON 围栏内，且没有逸出成为独立 HTML 行。没有修改其它人的文件。

复验命令（apps/frontend）：`pnpm exec vitest run tests/task-api-guide.test.ts tests/api-access.test.ts`，本机日志09:58:56，退出0；2 suites，19通过、0失败、0跳过（新增8，既有11）。`pnpm run typecheck` 退出0。范围 `git diff --check` 退出0。此结果替代上文18项的最终测试数量；此前失败与复验记录保留。P2已修复并复验，重新冻结本工作包；其余未验证项和责任边界不变。
