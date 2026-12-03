# 2.1.1 文档中心独立 AI 审查

## 范围、基准与方法

2026-12-03，在独立子会话执行；模式为独立审查，按 L2 对跨 Vue/Python 下载与公开资料链路复核。分支 `codex/v2.1.1`，HEAD `b0dd55c8e1461522ab85b2c3716c177294358705`。被审对象包含本轮未提交实现；不将 HEAD 当成全部实现已入库的证据。审查者未修改实现、测试、生成文档、dist 或发布包；仅写本报告与 `data/tmp/v211-review/` 合成探针。

独立阅读 `docs/user/`、资料生成器、Skill 打包器、服务器包白名单、文档中心/任务下载 Vue 组件及测试，并对照真实后台 `api/open_routes.py`、`services/open_api.py`、`api_tokens.py`、`accounts.py`、`runs.py`、参数协议与执行端 SDK。先自行判断，再向主线报告问题；未把其他作者报告当成审查结论。本记录是 AI 审查，不是人工评审。

## 发现与修复复验

|编号|等级/状态|位置与影响|独立证据与复验|
|---|---|---|---|
|R1|P2，已关闭|`docs/user/api-client.py:32,133` 原 HTTP 响应上限为 1 MiB，与合法 ScriptOutcome 的 1 MiB 上限相等；外层运行元数据导致合法大结果被拒绝，续查也无法获得结果。|独立探针调用真实 SDK `write_result` 产生 1,048,532 字节合法结果，经真实 `ScriptOutcome.model_validate`、`open_api.view`、`JSONResponse` 生成 1,049,132 字节响应；原客户端拒绝。主线将响应限制改为 2 MiB；原探针复跑 `rejection=null`。自动化新增临界合法大结果及超过 2 MiB 拒收用例，客户端共 24 用例通过。|
|R2|P2，已关闭|`docs/user/api-client.py:152` 原输出白名单丢弃真实后端外层 `error_code`、`message`；超时等 `result=null` 的终态失去排错信息。|独立 `show()` 探针输入 `timed_out / RUN_TIMEOUT / synthetic timeout detail / result=null`，原输出不含诊断。主线补入两字段并沿用递归脱敏；同一探针复跑保留两字段，新增测试验证 token/password 不泄漏。|
|R3|P2，已关闭|`scripts/build_server_bundle.py:256` 原来只比较 dist 与 public 副本，二者同时过时不会发现维护源已变化。|主线补入同一 Python 解释器调用 `build_document_center.py --check`，位于 Docker inspect/export 之前；独立核查调用顺序及失败传播，重新执行服务器包28用例通过，其中新增 stale 拒绝用例。真实生成器独立单测4项及维护源更新中的一次退出1共同验证检查行为。|

本范围未发现未关闭 P0/P1。主线另外报告并修复 Skill `references/connection.md` 的分发版本陈旧文字；独立实读确认当前为 2.1.1，兼容说明仍区分中台功能版本。

## 需求与证据追踪

|核查点|实现与检查|结果/边界|
|---|---|---|
|文档中心体验|`App.vue` 提供管理员/成员共同入口；`DocumentCenter.vue` 有搜索、分类、加载、失败重试、空状态、版本不一致提示；卸载中止请求，生成号防晚响应覆盖。|组件测试通过；独立打开主线增量后的成员/prefix长截图，文字、13项链接及完整AI规范在窄屏中可见，无明显裁切。本会话未操纵浏览器。|
|任务文档权限|`ApiTokenEditor.vue` 先获取当前网页身份可见任务，再按原持有人个人范围/平台范围、既有令牌白名单筛选；只读下载入口不调用令牌保存；创建/编辑未保存时明确标为草稿，过期/撤销明确不能恢复授权。|组件用例覆盖白名单、他人任务、只读、撤销、空列表、读取失败与重试。后端仍是真实权限裁决，不把下载解释为授权。|
|下载脱敏与 Markdown|`exampleParameters` 只读 name/kind，以固定虚构值替代 defaults；不导出 Token、前缀、CSRF、device/python 等配置；任务名 JSON 编码并使用自适应代码围栏。|恶意任务名/秘密标记/全部参数类型测试通过。导出任务名和参数名是设计用途；不能声称用户在名称里手工放入的秘密也会自动识别。|
|共享 HTTP 客户端|通用下载与 `taskApiGuide.ts ?raw` 嵌入均来自 `docs/user/api-client.py`；API 根地址、Bearer、POST/GET 路径、TaskParameter 数组与真实后台一致。无自动再次 POST；同 UUID/参数恢复、只查询已有运行、202 不等于成功、reconciling 非终态。|24 项 CLI 用例及独立真实序列化探针通过。未使用真实 Token、生产网络或业务系统。|
|终态/失败/跳转|真实 `runs.TERMINAL` 与客户端列表一致；仅 HTTP200 + finished=true + succeeded + result.status=success 返回退出0。全部失败终态返回1，未知/等待返回2。固定错误提示、拒绝全部 HTTP 跳转，不采信 result_url，HTTPS 默认验证证书。|测试覆盖 301/302/303/307/308 拒绝、HTTP错误、TLS/网络/协议异常、畸形/超大 JSON、等待/续查及敏感值脱敏。HTTP 为进程内隔离边界，未证明真实慢速网络下的严格总墙钟上限；urllib socket timeout 不能等同于整段下载总时限。|
|唯一维护源与公开清单|9 份用户资料直接取自 `docs/user/`，完整AI规范正文取自 `docs/standards/ai-script-integration.md`；SDK 唯一源为执行端 `script_sdk.py`，注入完整规范附录；完整 Skill 显式复制公开文件，Zip 内 SDK 与单独下载逐字一致；目录最终含13下载项及catalog共14文件。|资料生成4用例验证 SHA256/字节数、同源 SDK、完整规范第8节、Skill校验、缺源不部分生成、链接/额外文件拒绝；Skill37用例通过。增量独立探针验证完整正文及全部清单映射。|
|离线包边界与前缀|服务器包只允许 catalog 注册的 documents 文件，比较副本摘要，拒绝未登记/缺失/修改文件、隐藏项/秘密文件/链接，并在 Docker 操作前校验当前维护源；普通静态产物白名单保持。资料链接和 API 地址使用已校验 base path。|服务器包28用例通过，前端前缀/站外路径测试通过；Docker 导出边界在测试中模拟，不等于实际发行包构建或生产安装通过。|
|真实后台一致性|API 仅接受独立 Bearer；提交白名单/账号范围；历史运行限制原 token；省略/null/[]/数组参数含义；相对查询路径；账户状态、改角色、重置密码撤销令牌；结果不提供文件下载。|逐项对照真实实现，未发现文档虚构能力。PG/真实HTTPS测试本会话未执行。|

## 本会话实际执行

Windows / Python 3.12；前端使用现有 pnpm 环境；pytest 使用已有后台锁定环境并带 `--offline`。数据仅合成，无数据库写入。以下退出码均为真实观察值：

|命令（仓库根，另注除外）|退出码|结果|
|---|---|---|
|`python -m unittest discover -s tests/unit -p test_api_document_client.py -v`|0|修复前21通过；修复后24通过，0失败/跳过。|
|`python -m unittest discover -s tests/unit -p test_document_library.py -v`|0|4通过，0失败/跳过。|
|`uv run --project apps/backend --frozen --offline pytest tests/integration/test_server_bundle.py -q`|0|初次27通过；补维护源硬门禁后最终28通过，0失败/跳过。|
|`uv run --project apps/backend --frozen --offline pytest tests/integration/test_mcp_bundle.py -q`|0|首次37通过但1条子进程UTF8解码线程警告；设置 `$env:PYTHONUTF8='1'` 后复跑37通过、无警告、0失败/跳过。|
|`pnpm test -- tests/document-center.test.ts tests/task-api-guide.test.ts`（apps/frontend）|0|2文件、12用例通过，0失败/跳过。|
|`pnpm --dir apps/frontend typecheck`|0|vue-tsc 通过。|
|`uv run --project apps/backend --frozen --offline python data/tmp/v211-review/probe_client.py`|0|同一独立探针确认 R1/R2 先复现、后复验关闭；最终响应上限2,097,152，rejection=null，输出含诊断。|
|`python scripts/build_document_center.py --check`|先1后0|资料源更新中明确检测副本落后；主线刷新/构建后，审查者再次实际执行退出0；补完整规范后的最终增量再执行退出0，14文件、版本2.1.1校验通过。|
|`python -m pytest tests/integration/test_server_bundle.py -q`|1|系统 Python 没有 pytest；改用项目登记的 uv 环境后27通过，未安装新依赖。|

只读检索初期使用过两个错误的后台源路径，均显示不存在；随后通过 `rg --files` 定位 `services/open_api.py`、`api/open_routes.py` 后完成核查，不以错误路径形成结论。

最终审查另通过只读 Python 调用 `build_server_bundle.frontend_files(Path('apps/frontend/dist'))`，退出0；最初为16静态/13资料，补完整规范后增量探针实际验证为17个静态文件、14个documents文件；没有导出Docker镜像。最初调用的完整形式为：

```text
python -c "import sys; from pathlib import Path; sys.path.insert(0,'scripts'); import build_server_bundle as b; root, files=b.frontend_files(Path('apps/frontend/dist')); print('validated_static_files', len(files)); print('document_files',sum(p.relative_to(root).as_posix().startswith('documents/') for p in files))"
```

## 主线提供、审查者核对的最终证据

以下不是本子会话独立执行，不重复累计覆盖数量：

- 主线提供 `pnpm test` 198/198、退出0；`/autojobs/` 前缀 `pnpm build` 退出0。审查者实读 dist，确认产物为 `index-DgQonDZo.css`、`index-DwaLZzNl.js`，并执行上述最终freshness/静态文件检查。
- 主线提供分发65/65；审查者实读 `distribution-tests.xml`，确认 tests=65、failures=0、errors=0、skipped=0，包含服务器包28与Skill37项；与本子会话独立重跑计数一致。
- 主线提供 Edge E2E 根路径2/2、前缀2/2，均退出0；同样2用例在两部署路径重复，不能声称4条独立业务覆盖。审查者实读测试源码、4张管理员/成员root/prefix截图的存在及 `apps/frontend/test-results/.last-run.json` 的 passed/无failedTests；打开成员prefix截图做静态视觉核对。E2E用网页API合成响应隔离后台，仅文件下载是真实落盘，不能代表真实API授权联调。
- 完整规范增量后，审查者再实读 `browser-prefix.json`：msedge、`http://127.0.0.1:5187/autojobs/`，测试标题明确为13项真实下载，另有任务文档脱敏测试；两者均passed，stats expected=2、skipped=0、unexpected=0、flaky=0。这份JSON记录不能把此前12下载的root截图升级为13下载root实测证据；最终增量13下载已在prefix验证。
- 主线提供真实独占 Nginx 1.31.1 子路径静态站验证退出0。审查者实读 `static-site.json`，确认最终13项下载清单（含ai-script-standard.md）、SHA全部一致、index前缀正确、临时容器清理标记；并检查 `tests/integration/verify_document_site.py` 确实使用真实 `nginx.shared.conf.template`、只绑定回环随机端口、只读挂载dist、校验摘要/字节和nosniff、finally停止独占容器。未将此记录解释为TLS或生产部署通过。

## 完整AI规范增量审查

本次只复核新增公开规范及其目录/发布映射，没有重做全部审查。独立完整阅读新增源及维护指引：规范仅含平台接入约定、虚构D盘示例、CSV参考程序与SDK，无真实Token、账号、Webhook或业务数据；生成器只读取已声明的公开维护源，不读取本机配置。正文历史基线明确保留；附录另说明SDK与当前Skill/独立下载同源，没有把历史日期冒充新执行端版本。

执行 `python data/tmp/v211-review/probe_incremental.py` 退出0，逐字比较附录前正文、确认第1–9节齐全、SDK完整代码严格同源且位于附录结尾；检测全文Markdown链接为空，未引入下载后相对链接断裂。目录13项无重名，catalog+负载共14文件；逐项验证当前public/dist文件集合、所有字节、摘要、大小与生成器payload一致；`frontend_files`校验17静态文件通过。生成器4用例增量复跑退出0，0失败/跳过；`build_document_center.py --check`最终退出0。

维护指引/README导航已核：runbook、更新日志目标存在；主线收尾创建最终 `docs/delivery/2026-12-03-v2.1.1/report.md` 后，审查者实际执行 `Test-Path` 返回True，补齐此前暂未生成的最终交付报告链接。另实读 `artifacts.json` 确认13资料目录项、17静态摘要和production_updated=false。新增规范没有新增问题，不改变R1–R3关闭状态与原风险边界。

## 未验证与交付门禁

1. 本子会话没有独立执行真实 PostgreSQL、TLS 服务、浏览器 E2E、最终前端 build、Docker 导出、服务器包安装/升级。主线的浏览器/前端构建/静态Nginx证据如上单独归属；真实API/PG/TLS、生产安装/升级仍未验证。
2. 服务器打包已增加维护源硬门禁；仍需先生成/前端构建后打包，打包过程中不并行修改维护源。若维护源变化，需重新生成和构建。本会话没有以最终产物实打包来证明发布流程。
3. 未进行生产调用、真实群通知、业务效果、锁屏重启、人工验收或发布操作；没有 commit/push/部署。

独立 AI 审查结论：**有条件通过（限定上述代码、组件、主线证据核对与合成边界）**。R1/R2/R3已复验关闭，无本范围未关闭 P0/P1；最终资料freshness与静态文件检查通过。没有人工代码评审、开发最终确认或 CI 通过的证据，不能允许本报告自动代表发布批准。真实后台/TLS/生产操作仍按本报告边界保持未验证。

报告已在完整规范增量、最终13下载prefix/Nginx证据及导航目标核对后再次冻结；后续代码/资料源变化需重新评估相关结论。

Codex 自检通过不等于开发自测确认、人工代码评审、CI 验证或发布审批通过。
