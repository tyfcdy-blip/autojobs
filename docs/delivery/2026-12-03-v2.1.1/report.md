# AutoJobs 2.1.1 文档中心交付报告

日期2026-12-03，规则1.0.0，模式全过程开发，L2。基准`b0dd55c8e1461522ab85b2c3716c177294358705`，分支`codex/v2.1.1`。用户明确要求删除另一会话草稿后重新实现；已定点清理19份未跟踪草稿、恢复14份已修改草稿，不删除历史提交、发布包、配置或业务数据。没有沿用草稿实现或测试结果充当本轮证据。

## 一、任务闭环

|需求/工作包|最终实现|用例/实际结果|状态|
|---|---|---|---|
|DOC01 用户资料集中下载|docs/user维护源、build_document_center、DocumentCenter/documentLibrary|13下载+1目录；原完整AI规范正文保留、SDK附录与执行端唯一源一致，Skill清单/SHA同版|完成|
|DOC02 文档入口和检索|App导航、分类/搜索、加载/失败/重试/卸载取消|管理员/成员均进入，关键词无结果可恢复；实际Edge与移动宽度检查|完成|
|DOC03 按任务导出API说明|taskApiGuide、ApiAccessPage/ApiTokenEditor|创建勾选、签发后、既有令牌只读下载模式；真实Blob文件落盘；不导出Token/前缀/CSRF/默认参数/设备或解释器路径|完成|
|DOC04 可使用的接口示例|docs/user/api-client.py唯一标准库维护源，通用下载与专属MD内嵌共用|24项CLI/协议测试；不自动重复POST、结果续查、完整数组/空数组、双重成功条件、错误与秘密保护|完成|
|DOC05 版本及发行边界|中台/Skill2.1.1、前端构建生成资料、服务器打包显式白名单及维护源check|/autojobs/前缀构建、65分发回归、Nginx1.31.1真实静态服务13下载摘要一致|完成；未生成服务器升级归档/未部署|
|DOC06 跨模块回归/独立复核|198前端、28新Python、分发及真实浏览器、独立报告|见下方证据和专项报告，无已知未关闭P0/P1|完成|

资料包括快速开始、电脑接入、任务/参数/定时/环境规则、脚本简明规范、之前的完整AI接入规范、Codex/Skill说明、HTTP接口文档、标准库API客户端、账号/钉钉、系统更新日志、SDK、Skill ZIP及SHA。界面当前资料13项，SDK/规范/Skill同源。按版本的用户更新日志唯一维护源为`docs/user/changelog.md`，后续版本修改此源并构建，不把验收记录当更新日志。

任务文档只挑选已可见且被选定任务的标识与参数模式，全部值替换为安全示范。既有令牌下载只读展示，不保存或修改授权，过期/撤销/只读/未保存状态明确说明；下载不是授权。根地址保留当前站点子路径，要求相应HTTPS入口，不把本机HTTP端口宣称成已配置TLS。Python示例是唯一维护源，不复制多份客户端实现；默认submit只受理退出2，result续查，可加0–300秒有限等待，业务成功需终态及SDK成功结果。

本轮不改数据库schema、鉴权/任务归属、运行接口、设备身份、配置或计划。后端只有版本元数据与锁文件包版本变更，MCP运行时仍为2.0.1，协议保持。前端与静态资料本地构建完成，未将它称为服务器升级包。实际生产2.1.1部署未执行。

## 二、测试证据

Win11本机，Python3.12.7、既有Node/pnpm、实际Edge。数据为合成账号/任务、虚构Token、临时目录；不调用生产、真实业务/钉钉或创建真实调度轮次。浏览器仅既有会话/API边界合成，文件下载、Blob、源代码、构建与Nginx真实执行；标准库客户端HTTP响应边界隔离，TLS opener策略实检，不声称实际TLS握手或外部系统调用已完成。

|层级|实际结果|证据|
|---|---|---|
|前端全量|198通过、0失败、0跳过，18 suites，exit0|pnpm --dir apps/frontend test，最终8.80秒|
|新资料/客户端Python|28通过（24客户端+4生成器），0失败/跳过，exit0|两个test_*document*.py实际CLI/文件/打包测试；独立报告|
|全根unit额外回归|55执行：52通过、0失败、3跳过，exit0，32.123秒|含上述28；另24模板通过/3既有符号链接用例因Windows权限OSError跳过，不重复累计28|
|分发/离线包|65通过、0失败/跳过，exit0，8.24秒|[distribution-tests.xml](distribution-tests.xml)，28服务器包+37Skill|
|真实浏览器|2项用例根路径与子路径均通过，最终13项资料前缀复验2/0/0/0，exit0|[browser-prefix.json](browser-prefix.json)，expected=2、unexpected=0、skipped=0、flaky=0；相同用例重复不按4项独立覆盖累计|
|生产路径静态站点|真实Nginx1.31.1、生产location模板、/autojobs/、13下载SHA一致，exit0|[static-site.json](static-site.json)，临时容器已清理并实际检查不存在|
|构建/静态|TypeScript随build通过；Ruff显式backend规则、compileall、Skill结构、模板检查、资料check、diff检查通过|命令如下，均exit0|

核心独立用例293项通过（198+28+65+2），额外模板回归24通过/3环境跳过；独立评估和重复前缀执行不再叠加。完整后端303项非本轮重跑，不将上轮结果算本轮；本轮未改后端业务或权限。数据库、真实设备脚本、恢复迁移与容量压测不适用此纯资料/界面改动；真实新API调用与人工验收仍未验证。

实际命令（根目录；设置PYTHONUTF8=1）：

```powershell
python -m unittest discover -s tests/unit -v
uv run --project apps/backend --frozen pytest tests/integration/test_server_bundle.py tests/integration/test_mcp_bundle.py -q --junitxml=docs/delivery/2026-12-03-v2.1.1/distribution-tests.xml
pnpm --dir apps/frontend test
uv run --project apps/backend --frozen ruff check --config apps/backend/pyproject.toml scripts/build_document_center.py scripts/build_server_bundle.py tests/unit/test_document_library.py docs/user/api-client.py tests/unit/test_api_document_client.py tests/integration/test_server_bundle.py tests/integration/verify_document_site.py
$env:VITE_BASE_PATH='/autojobs/'
pnpm --dir apps/frontend build
$env:AUTOJOBS_E2E_BROWSER_CHANNEL='msedge'
$env:AUTOJOBS_E2E_PORT='5187'
pnpm --dir apps/frontend exec playwright test e2e/document-center.spec.ts --reporter=json > docs/delivery/2026-12-03-v2.1.1/browser-prefix.json
python tests/integration/verify_document_site.py
python scripts/build_document_center.py --check
python scripts/check_project.py
python -m compileall -q scripts/build_document_center.py scripts/build_server_bundle.py docs/user/api-client.py tests/unit/test_api_document_client.py tests/unit/test_document_library.py tests/integration/verify_document_site.py
python C:/Users/JIE/.codex/skills/.system/skill-creator/scripts/quick_validate.py skills/autojobs-automation
git -c core.safecrlf=false diff --check
```

默认根路径E2E在未设置VITE_BASE_PATH时执行，2项通过。首次E2E因5173已有本地服务而拒绝启动，未杀现有服务，新增受校验的测试端口环境变量并使用5187。此前新前端卸载测试首次因未等待Vue更新导致1失败/196通过，补充nextTick后复验198全过；未降低业务断言。Vite初次禁止精确外部raw源，按当前Vite规则仅加入公开示例.py及其?raw精确路径，不放开其它目录，复验通过。Ruff初次I001已排序，所有适用规则复验通过。记录失败原因，不把失败当通过。

## 三、缺陷、产物与风险

开发自检和独立复核共关闭4项P2：任务名在普通Markdown可能注入HTML（改自适应代码围栏并加恶意内容测试）；1MiB合法脚本结果加HTTP外层超过旧读取上限（改2MiB并复现1049132字节合法响应）；空结果超时的外层message/error_code被过滤（加入脱敏白名单）；public与dist同时过时可能仍打包（复用生成器check作为Docker前硬门禁）。独立报告对应R1/R2/R3以及任务文档作者报告如实列出，最终无已知未关闭P0/P1。

[artifacts.json](artifacts.json)记录同版13资料、14个生成文件、17前端静态文件的逐项摘要/长度及版本核对。前缀构建入口为index-DwaLZzNl.js / index-DgQonDZo.css。生成目录被Git忽略，维护源和生成器进入Git，dev/build自动生成，不需要提交ZIP复制品；离线发行器仅为显式登记的下载扩展放行，并逐项比对维护源、公有副本、dist，未全局放开任意py/md/zip。

已只读核对本地http://127.0.0.1:5173/：目录版本2.1.1、13项资料、App编译输出包含DocumentCenter；这是现有开发服务的前端核对，未登录真实账号或擅自重启进程。真实浏览器截图：[桌面](screenshots/document-center-desktop-prefix.png)、[成员移动宽度](screenshots/document-center-member-prefix.png)。

通用资料是公开静态文件，可被匿名读取，必须无秘密。任务专属MD只在浏览器中生成，不上传为公有资料。示例的HTTP超时/轮询期限不等同于恶意慢速逐字节服务的绝对墙钟截止；生产调用方应结合运行环境配置。动态网页/业务输入文件、外部API真实响应、真实TLS、同事客户端和实际群送达未验证。

无数据库或存量数据变化，不能把资料更新当生产升级完成。后续需匹配的应用/静态更新包；按既有同schema保护路径发布并核对配置。恢复使用原应用/静态版本，不删除设备身份或重置任务；已有2.1迁移降级限制继续适用，不执行DB降级。

Git回执：51份公开源码/资料/测试证据提交为`989f9eb69c0795ca8e98f8f0aab9586eb78ee56e`（`feat: add 2.1.1 document center and task API guides`）。2026-12-03经`pwsh -NoProfile -File scripts/github_sync.ps1 -Action push`推送官方远端`https://github.com/tyfcdy-blip/autojobs.git`的`codex/v2.1.1`，退出0；随后`-Action check`退出0，远端摘要与本地HEAD一致，工作区干净。暂存差异检查退出0；秘密特征扫描首次命中既有私钥检测测试的synthetic-key文本，逐字与HEAD原有合成夹具比对后分类，未忽略其它命中，最终未分类秘密及私有配置路径均0。此段实际回执后续单独文档提交，不改变已验证应用或资料，不假称CI/生产发布已完成；未合并main或创建tag。

## 四、质量状态

|项目|状态|
|---|---|
|Codex开发完成|是，按用户要求从2.1基线重做|
|测试计划/用例已生成|是，[plan.md](plan.md)|
|自动化测试已执行|是，核心293通过，另24模板通过/3环境跳过|
|人工验证已执行|未执行人工验收；截图为自动浏览器证据|
|剩余未验证项|生产部署、真实API/TLS/业务及同事客户端、CI|
|独立复核通过|限定范围有条件通过，[独立报告](independent-review.md)|
|CI通过|本轮未验证|
|开发最终确认|待用户验收|
|人工代码评审通过|未执行人工评审|
|允许发布|本地开发/资料交付完成；未执行生产发布|

AI自检有条件通过。下一门禁：本地用户验收和匹配的服务器更新包验证，不在本轮擅自部署生产。

**Codex自检通过不等于开发自测确认、人工代码评审、CI验证或发布审批通过。**
