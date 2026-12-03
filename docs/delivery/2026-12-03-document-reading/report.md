# 2.1.1 在线阅读、品牌与分页优化交付

2026-12-03，规则1.0.0，模式全过程开发，L2（前端文档解析、公共分页与多调用方）。基准`codex/v2.1.1` / `14016de7e0f174d8421d15eeb67db775c374aa0f`，开工Git干净。本轮沿用2.1.1，承接用户给出的二级页签/在线阅读参考图、版本/开发者`@iexi`与Logo、10/20/50分页要求。没有修改账号、数据库、任务/配对/令牌/定时数据，不接入生产；上轮本地密码例外不进入产品代码或此分发包。

## 一、任务闭环

|需求|实现|用例与结果|状态|
|---|---|---|---|
|READ01 二级页签/在线浏览|DocumentCenter、documentReading、documentCenter.css|四页签、左目录/中正文/右章节，全部13资料仍可达，文本限流/大小/SHA/UTF8、失败重试、取消与旧响应隔离；8组件用例及实际浏览器|完成|
|READ02 Markdown/代码/复制|DocumentReader、markdownDocument、marked精确锁定18.4.0|语义表格/列表/引用/标题/代码、首H1隐藏、唯一ID、HTML仅文本、危险链接/外部图片拒载、py/txt保真；21专项|完成|
|READ03 版本/作者/Logo|App、LoginPage、BrandLockup、brand.css、index及public/brand|版本来自package.json，开发者精确@iexi；登录/侧栏/会话共用图标，32/192favicon；真实浏览器根与子路径资源/窄屏|完成|
|PAGE01 全局条数选择|usePagination、PagePagination、api.ts及8类列表调用方|10/20/50真实page_size，切换归1、保留筛选、pending禁止重复、缩水页可回有效页；15专项/107相关回归与8导航浏览器|完成|
|READ04 整合与发行|构建/静态白名单/真实Nginx验证、独立复核|238前端、65分发、28资料Python、4浏览器、21静态/13文档/3PNG/第三方声明完整性|本地完成，生产未发布|

页签为使用指南、API参考、资源与Skill、版本记录。默认打开快速开始，右侧章节仅在宽屏出现；手机可展开目录。正文和目录独立滚动，保留全文、代码复制及原文件下载。ZIP按安装资源展示说明/摘要/下载，不当二进制正文；Python及校验文本也可读。正文只读取登记文本，最多512KiB，完整大小/SHA与目录一致后解码，避免把SPA兜底或旧副本展示为文档。

分页覆盖设备（总览/电脑）、任务（含定时/环境）、运行、通知记录、账号、API令牌、MCP令牌、任务版本。新API参数置于可选末尾并默认20，原内部全页读取省略参数时兼容；各页面独立设置，不跨会话记忆。改变条数回第一页且保留条件。总数变更不会自动额外后台跳页，越界页点击上一页可直接回有效范围。

图标由内置图像工具生成并针对性编辑，真实透明PNG已保存进项目，不是手画占位或引用临时路径。AJ流转路径/上行箭头和浅青节点；高分辨率图1254×1254，派生32/192 PNG保留透明。界面使用192图而非508KB原图；原图供设计交付。来源、最终提示词和工具模式见[品牌记录](brand-image-prompt.md)。用户只指定借鉴阅读结构，没有复制火山方舟品牌。

## 二、测试证据

本机Win11、Python3.12、项目既有Node/pnpm锁定环境、实际Edge。浏览器会话/API为合成边界，正文、Markdown DOM、真实剪贴板写后读取、Blob下载、PNG资源和Nginx静态服务真实执行；不读现有剪贴板秘密，不写真实业务系统/钉钉。

|层级|结果与计数|证据|
|---|---|---|
|前端全量|20文件238通过、0失败/跳过，exit0|pnpm --dir apps/frontend test；包含8阅读、21renderer、15分页；作者41/107等是重复子集不再累加|
|资料/离线发行回归|65通过、0失败/跳过，exit0，23.48秒|[distribution-tests.xml](distribution-tests.xml)，server_bundle28+Skill37|
|Python资料/示例|28通过、0失败/跳过，exit0，2.642秒|unittest test_*document*.py；未改接口客户端或SDK实现|
|真实浏览器|4用例通过、0失败/跳过/flaky，exit0|[browser-prefix.json](browser-prefix.json)：管理员/成员13资料阅读和下载、全文/代码复制与TOC/故障重试、任务MD脱敏、8导航分页与390px不溢出|
|构建/类型|/autojobs/构建exit0，102模块，vue-tsc通过|CSS index-8YyCQ8QF.css / JS index-DimO7gsC.js|
|真实静态服务|13下载+3PNG+许可证说明均与dist原字节一致、路径一次前缀、容器清理|[static-site.json](static-site.json)，真实nginx:1.31.1和生产location模板，exit0|
|静态与完整性|资料check、模板检查、限定Ruff、差异与21静态摘要一致|[artifacts.json](artifacts.json)；只做适用检查，不冒称业务后端/CI已重跑|

上述核心335项独立用例通过（238+65+28+4），重复复验不叠加。独立评估另外实际执行238全量及3个临时边界复验，见[独立报告](independent-review.md)；这是独立AI复核，不称人工评审。

实际命令（根目录；PYTHONUTF8=1）：

```powershell
pnpm --dir apps/frontend typecheck
pnpm --dir apps/frontend test
uv run --project apps/backend --frozen pytest tests/integration/test_server_bundle.py tests/integration/test_mcp_bundle.py -q --junitxml=docs/delivery/2026-12-03-document-reading/distribution-tests.xml
python -m unittest discover -s tests/unit -p 'test_*document*.py' -v
$env:VITE_BASE_PATH='/autojobs/'
pnpm --dir apps/frontend build
$env:AUTOJOBS_E2E_BROWSER_CHANNEL='msedge'
$env:AUTOJOBS_E2E_PORT='5187'
pnpm --dir apps/frontend exec playwright test e2e/document-center.spec.ts e2e/pagination.spec.ts --reporter=json > docs/delivery/2026-12-03-document-reading/browser-prefix.json
python tests/integration/verify_document_site.py --evidence-dir docs/delivery/2026-12-03-document-reading
python scripts/build_document_center.py --check
python scripts/check_project.py
uv run --project apps/backend --frozen ruff check --config apps/backend/pyproject.toml tests/integration/verify_document_site.py
git -c core.safecrlf=false diff --check
```

最终退出0。新Nginx证据写本目录，不覆盖首次2.1.1交付。截图：[桌面阅读](screenshots/document-center-desktop-prefix.png)、[成员移动阅读](screenshots/document-center-member-prefix.png)、[品牌侧栏](brand-sidebar.png)。截图由自动浏览器生成，目视核对为AI自检，不假称用户验收。

## 三、缺陷、依赖与发布边界

已关闭3项P2：分页总数从61缩为1/0时第4页上一页事件被拒绝（目标clamp并有组件/API链路/独立复验）；TOC滚动只关注h2/h3遗漏其他级别（按outline ID匹配并独立测h4/后续h1）；Vite将`%BASE_URL%` favicon在dev子路径重复添加前缀（改root公共资产路径由Vite处理，实际浏览器与Nginx核对一次/autojobs/）。

初次E2E另有全文复制比对失败，原因为Windows系统剪贴板把LF规范为CRLF；测试仅归一平台换行后逐字符比较，不修改业务文本或隐藏断言。并行重写DocumentCenter时的暂时缺失使其他worker typecheck无法收集，文件完成后全量复验通过；旧下载列表断言已改为逐页签逐文件阅读/下载验收，覆盖保留且增强，不删失败测试绕过。原Chromium未安装改用已有Edge；通知合成fixture已修正；最终无跳过。

新增普通前端依赖marked18.4.0（Node>=20，项目要求Node24），精确锁版本、未升级Vue/核心栈。只调用lexer，不使用其HTML输出；渲染由Vue文本节点完成，外链仅明确HTTP(S)、不自动加载图片。官方来源 https://marked.js.org/using_advanced ，上游发行LICENSE原文已完整保存在`public/marked-notice.html`，含Marked MIT和其Markdown声明，不擅自替项目新增开源许可。独立复核逐字核对notice与已安装版本LICENSE。相对/页内Markdown链接当前显示文本，章节通过右侧TOC导航；不宣称完整浏览器Markdown平台或安全认证。

未验证：真实生产部署、外部业务API/TLS/执行电脑任务、长期运行/恶意慢速服务器、同事终端、人工验收与GitHub CI。现有模板CI还包含Python3.11矩阵；资料生成器本轮按Python3.12验证，没有将本机通过冒充其他Python/托管环境已通过。没有改数据库，迁移/数据恢复门禁不适用；本地账号及密码未受本轮影响。

静态前端、资料、品牌已构建可本地体验，没有生成或部署正式服务器升级归档。后续按同schema更新流程发布配套应用/静态资料并核对配置；不重新配对、重建任务、清库或降级数据库。回退为恢复本轮前的前端/资产后重构建，未实际执行生产回滚。

Git回执：55份公开实现/品牌/文档/测试证据提交为`c08d231744513de1e1e937c789d042fdfbdbc2b2`（`feat: refine document reading, branding and global pagination`）。2026-12-03通过`pwsh -NoProfile -File scripts/github_sync.ps1 -Action push`推送官方远端`https://github.com/tyfcdy-blip/autojobs.git`的`codex/v2.1.1`，退出0；随后同脚本check退出0，远端与本地HEAD摘要一致，工作区干净。55暂存内容的完整令牌/私钥等特征及私有配置路径扫描均0，暂存差异检查退出0；该有限扫描不冒称任意秘密形式的通用证明。此段真实回执另补文档提交，不改变已验证产物，不合并main或创建tag，也不将Git推送称作CI/生产发布通过。

## 四、质量状态

|项目|状态|
|---|---|
|Codex开发完成|是，三项追加需求完成|
|测试计划/用例生成|是，[plan.md](plan.md)及专项作者报告|
|自动化测试执行|是，335核心用例与真实Nginx资源验证|
|人工验证执行|未执行人工验收；截图核对为AI自检|
|剩余未验证项|生产、真实业务/TLS/终端、CI及不同Python矩阵|
|独立复核通过|本地限定范围通过，见独立报告最终回执；保留未验证边界|
|CI通过|本轮未核验GitHub CI|
|开发最终确认|待用户验收|
|人工代码评审通过|未执行人工评审|
|允许发布|本地交付完成，未执行生产发布|

AI自检有条件通过，无已知未关闭P0/P1；下一门禁为用户本地验收及匹配的服务器包验证。

**Codex自检通过不等于开发自测确认、人工代码评审、CI验证或发布审批通过。**
