# 定时入口、页面导航与参数交付报告

日期：2026-11-20（Asia/Shanghai）。模式：全过程开发；等级L3，涉及跨端执行协议、Windows文件访问与并发状态。规则AGENTS.md 1.0.0。基准分支 `feat/m1-device-monitoring`、提交 `179627cfeeae6d3e405dcf7a22f06689ecebad36`。本轮增量保留全部已有未提交工作，没有commit/push、数据库结构迁移、存量记录批改或云端部署。

报告状态：本轮开发、自动测试、独立AI复核及本机服务恢复完成，等待用户最终验收；没有生产发布或人工评审通过的声明。

## 1 任务闭环

| 需求 / 工作包 | 最终行为 / 实现 | 用例与状态 |
| --- | --- | --- |
| 1 页面分层 / M1 | TasksPage、DeviceDashboard、RunsPage详情替换列表，返回保留页码/筛选/滚动；TaskDetail、TaskEditor、RunDetail、NotificationsPage页签分组 | U01，组件与真实浏览器通过 |
| 2 快速看到定时 / M1 | 任务管理“定时任务”入口；每日时间、下次计划、电脑、状态直接显示；列表直接编辑及启停。后端all/configured/enabled/paused先过滤后计数分页 | U02，跨20条分页数据/API/浏览器通过 |
| 3 总览直达 / M1 | 总览“已开启定时 N 个”直接打开enabled筛选，未配置与已暂停明确区分 | U02，组件与真实浏览器通过 |
| 4 参数 / M2 | 默认参数表格、手动本轮副本、定时默认值；Run.snapshot冻结历史，Run详情查看实际参数；旧PUT省略字段保留配置 | U03/U04，协议、真实PostgreSQL与浏览器保存/执行通过 |
| 5 远端路径 / M2 | 执行电脑输入文件/目录及输出文件/目录检查，JSON文件/SDK传参，工作目录不变；输出目录须存在，不覆盖业务文件；检查Job限时10秒 | U06/U08，真实Win11中文目录、缺项/只读/超时通过，现场边界见风险 |
| 兼容与交付 / M3 | agent0.3.0、protocol0.2.0（wire仍0.1）；0.2无参兼容，有参明确要求升级；原身份离线升级/回退；CSV示例 | U05/U09/U10，真实TLS/离线venv/Windows脚本通过 |

主要变更范围：`apps/frontend/src/`及组件测试；`apps/backend/`任务API、快照、派发/事件鉴权及测试；`packages/protocol/`参数模型；`apps/agent/`请求、路径检查、runtime、SDK及测试；`examples/parameters/`、`scripts/build_parameter_example.py`、LAN启动器README、集成/E2E夹具及规范文档。没有新增第三方依赖、改变Python/Vue路线、改变同机串行和失败不自动重跑规则。

参数最多64项、32KiB，名称ASCII标识符，文本2048字符；数字有限且整值不超JS安全整数范围，路径须为普通Windows绝对路径。网页不会替换脚本中写死的路径；业务脚本须主动调用`get_parameters()`。文件来源不是管理网页电脑，平台不自动上传输入或下载输出。

## 2 测试证据

环境：当前Win11、Python3.12、Vue/TypeScript/Vite锁定依赖、Microsoft Edge、真实本机PostgreSQL（54329）。每项API/E2E使用随机schema和临时账号/目录，结束清理自己的进程与数据；不修改public试点数据、不向真实钉钉发送消息。计划与矩阵见 [plan.md](plan.md)。

| 检查 | 实际命令 / 工作目录 | 结果 |
| --- | --- | --- |
| 后端完整回归 | 根目录注入仅当前进程的AUTOJOBS_TEST_DATABASE_URL后，`apps/backend/.venv/Scripts/pytest.exe apps/backend/tests -q` | 最终110通过，0失败/跳过，45.17秒，退出0 |
| 后端静态/类型/构建 | `apps/backend/.venv/Scripts/ruff.exe check apps/backend/src apps/backend/tests`；同工具`format --check`；`apps/backend/.venv/Scripts/mypy.exe --config-file apps/backend/pyproject.toml apps/backend/src`；`uv build --project apps/backend` | 39文件格式、28模块类型和wheel/sdist通过，均退出0 |
| 协议全量 | packages/protocol下`uv run --no-sync pytest -q`，Ruff、Mypy、`uv build --offline` | 103通过，0失败/跳过；4模块类型及构建通过 |
| agent全量与补充 | apps/agent下`uv run --no-sync pytest -q`；新增路径超时/清理失败2项单独运行；Ruff、Mypy、`uv build --offline` | 全量251通过，另2项补充通过；29文件类型及构建通过。补充项未冒充又一次完整回归 |
| 前端 | apps/frontend下`pnpm typecheck`、`pnpm test`、`pnpm build` | 最终8文件91项通过，0失败/跳过；类型和生产构建退出0，独立复核再次执行通过 |
| 真实浏览器全回归 | apps/frontend下设置AUTOJOBS_E2E_BROWSER_CHANNEL=msedge，`pnpm test:e2e` | 4场景全部通过，4.7分钟，退出0；含旧设备断连/撤销、完整平台与故障恢复、新定时/参数链路 |
| UI视觉/保存及最终修复增验 | 同目录`pnpm exec playwright test e2e/usability-parameters.spec.ts` | 视觉/保存增验1通过/51.1秒；最后竞态修复后再执行1通过/54.3秒，退出0。桌面弹窗>800px、表格不横滚、定时保存及默认参数实际修改保存通过；不是6个不同场景 |
| 参数示例 | 根目录`uv run --project apps/agent --no-sync python -m pytest tests/integration/test_parameter_example.py -q` | 最终10通过，1.95秒，退出0；正常4行/35数量、中文目录、已有文件不覆盖、错表头/列、空/无匹配、1001文件上限 |
| 升级/回退 | 根目录`apps/backend/.venv/Scripts/python.exe tests/integration/verify_parameter_upgrade.py --host <本机LAN配置host> --wheelhouse data/tmp/parameter-wheelhouse --evidence data/tmp/parameter-upgrade-evidence-v3` | 退出0；0.2真实配对→0.3离线更新→同身份参数执行→缺路径阻断→0.2回退→无参执行，2组综合场景通过 |
| 启动器/配对回归 | 根目录`uv run --project apps/backend --no-sync python -m pytest tests/integration/test_lan_bundle.py -q`；agent环境运行test_pairing_dialog.py | 23通过/10.39秒；12通过/3.99秒；退出0 |
| 根增量静态 | `uv run --project apps/backend ruff check scripts/build_parameter_example.py tests/integration/test_parameter_example.py tests/integration/verify_parameter_upgrade.py examples/parameters/merge_csv.py`；相关`compileall`；`git diff --check` | 退出0；Git只有既有换行提示，未格式化范围外文件 |
| 工程检查与E2E类型 | 根目录`python scripts/check_project.py`；apps/frontend下`pnpm exec tsc -p tsconfig.e2e.json` | 退出0；工程38必要文件/13目录/配置有效。工程检查本身不代表业务CI通过 |

独立证据另见 [后端审查](review-backend.md)、[执行端审查](review-runtime.md)、[前端审查](review-frontend.md)。后端独立复验31通过；执行端独立90项（含重复覆盖，不能与全套相加当新用例数），另真实Job超时10.12秒清理确认；前端跨语言34组Windows路径结果一致。

交付包校验：`data/tmp/parameter-delivery-v2/verification.json`记录文件哈希。Agent ZIP 10,571,440字节，SHA256 `0949864745878de0e11e6f568ed40ce2d863af4d46b45f336917026026df3fc0`；参数示例及数据ZIP 6,998字节，SHA256 `9e3397cef67368dd6de524770f65ff63297a5f7d218c8b37ee8e5788553d9efd`。逐文件清单校验通过，不含state/.venv、私钥、业务凭据或生产数据；示例入口与SDK逐字节匹配当前源码。

中间失败如实记录：升级夹具最初选loopback被既有LAN入口策略拒绝、上传遗漏Content-Type返回415，均修正测试后v3通过；混合测试选错Python环境分别缺cryptography或autojobs_agent，拆回各自现有环境后23+12通过，未新增依赖。根Ruff直接检查旧platform_fixture曾命中原有BLE001宽异常转协议错误写法，本轮未修改该旧处理；新增文件按根规则检查已通过。新增旧布局组件选择器、Response重复消费等测试夹具问题已修正复验，未删测或降断言。

## 3 缺陷、风险与回滚

- P1 B01：旧客户端PUT省略parameters导致已有参数清空。确定性复现200/3项→0；修复省略保留、显式[]清空，回归及独立复验关闭。
- P1 B02：环境回执实际先锁设备再任务，与入队任务锁形成死锁；真实复现503/SQLSTATE40P01。改任务锁→带锁刷新重鉴权→运行锁，验证等待期间撤销仍401；确定性交错和全回归关闭。
- P2 F01：参数弹窗被基础样式覆盖成540px，桌面表格横滚。局部CSS优先级修正为860px，窄屏max-width保留，真实截图/尺寸断言通过。
- P2 R01：CSV示例先枚举全部文件再限制1000。改为os.scandir增量枚举、1001项即止（避免Python3.12 Path.glob底层全量收集），1001项用例通过。
- P2 F02/F03，已关闭：启停/保存遇在途旧GET可能回退显示，局部取消失效读取并应用确认配置/重新取得服务端分页；隐式与显式空参数换入口重试现在复用原键及原payload，避免冲突或重复提交。新增6个固定交错/重试测试；91项全量、独立复验与最终真实浏览器通过。

本机已恢复：`scripts/start_local.ps1`及`scripts/start_lan_host.ps1`退出0，网页 `http://127.0.0.1:5173`、LAN设备入口 `https://192.168.1.5:8443`健康。使用原管理员登录做只读冒烟后退出该会话：5个现有任务均返回合法参数字段；已配置定时0、已开启0，与总览一致；两台已配对设备均online/worker_online为true，本机0.3.0、远端0.2.0。证据在`data/tmp/parameter-delivery-v2/local-smoke.json`。没有替用户设置业务执行时间或运行真实脚本。

未验证：新0.3执行端在用户那台Win10的现场安装/业务路径、企业UNC/映射盘断连及权限、真实目录DACL拒绝、强制结束文件探测时网络盘临时探针清理、整机锁屏/注销/重启、真实钉钉群、云端负载/生产部署、人工评审与用户最终验收。现有只读文件、真实Windows进程/断连/限时清理测试不能替代这些现场事实。文件预检只证明检查时权限/存在性，业务脚本仍需处理随后变化。

升级：先暂停该电脑后续计划，完成当前轮次并取消排队；用原包“停止执行端”，备份原ZIP，将新包文件覆盖回原固定目录并启动。保留state/.venv/账本，依赖清单变化触发离线升级，不重新配对。回退同样先处理活动与队列、暂停有参定时，再覆盖旧包；旧0.2不能读取带新字段的待执行请求，禁止绕过停止门禁或删除账本。中台回退也须暂停有参任务，原代码无法理解新参数；无数据库迁移，不应恢复旧数据库备份覆盖本轮产生的业务记录。

## 4 质量状态

| 项目 | 当前状态 |
| --- | --- |
| Codex开发完成 | 是，五项优化及本地服务恢复完成 |
| 测试计划/用例已生成 | 是，U01—U10可追踪 |
| 自动化测试已执行 | 是，完整与专项证据见上表 |
| 人工验证已执行 | 未执行本轮人工验收；Codex已查看实际截图 |
| 剩余未验证项 | Win10现场/真实共享与DACL/整机行为/真实钉钉/云端性能与部署 |
| 独立复核通过 | 是，后端/执行端/前端独立AI复核完成，范围内P0/P1/P2已关闭 |
| CI通过 | 未执行，不能推测 |
| 开发最终确认 | 用户最终验收未取得 |
| 人工代码评审通过 | 未执行 |
| 允许发布 | 未批准生产发布；本轮仅既有授权下的本机试点 |

AI自检结论：**有条件通过**。本机功能与关键自动化证据通过、无未关闭P0/P1；Win10新版现场、企业共享路径、真实群送达及人工验收等边界仍未验证。下一门禁为用户最终测试验收，正式发布前还需CI与人工专项评审。Codex自检通过不等于开发自测确认、人工代码评审、CI验证或发布审批通过。
