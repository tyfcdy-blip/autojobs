# 百度关键词截图任务交付记录

日期：2026-11-23。模式：全过程开发。等级：L3，涉及百度外部访问及中台通知边界；本次只开发独立任务包、进行本地验证，没有部署或修改生产任务。

## 1. 任务闭环

基准为 `feat/m1-device-monitoring` / `179627cfeeae6d3e405dcf7a22f06689ecebad36`。工作区已有大量未提交修改，全部保留；本次未 commit、push、修改数据库或升级平台依赖。

已确认目标：读取执行电脑无表头 Excel 的指定列；逐词搜索百度，保存搜索结果首页整页截图；输入文件与输出目录由中台参数指定；全部完成才返回成功，成功通知复用中台已有开关。

实施及用例计划见 [plan.json](plan.json)。本次新增 `examples/baidu_keywords/` 三个 Python 模块及 README、`scripts/build_baidu_keyword_package.py`、两项 `tests/integration/test_baidu_*` 测试模块及本目录证据；在 `docs/README.md` 和 `scripts/README.md` 增加导航。平台业务逻辑、公共协议、数据库和锁定依赖未改。

| 任务 / 工作包 | 实现 | 用例与结果 | 状态 |
| --- | --- | --- | --- |
| BAIDU-01：参数、Excel | task_files.py | 文件模块 56 项：无表头、A/B/AA、多表/起始行、空/重复/非法值、缺文件、尺寸低报、扫描/数量上限、目录保护 | 本地通过 |
| BAIDU-02：搜索截图 | baidu_browser.py | 真实本地 Edge：新搜索框、连续当前查询、整页 PNG、超时、旧查询、验证码、超大页面、取消；外部百度首词遇验证码 | 本地通过；百度成功链路未通过 |
| BAIDU-03：结果写入 | main.py | 真实 Excel/SDK/文件，成功、部分失败、停止后保留完成项、目录不覆盖、CSV 公式防护、清理/写入失败 | 本地通过 |
| BAIDU-04：任务包及通知 | builder、现有 SDK/notify_run | ZIP 协议、依赖、源码与校验和；7 项既有通知策略回归 | 包及策略通过；真实群送达未验证 |

BAIDU-02/03/04 的包与浏览器模块共 15 项，连同文件模块共 71 项，不重复计数。场景输入、步骤、预期由测试函数和参数化断言保留，逐用例实际结果见 [tests.xml](tests.xml)。

制品：`data/tmp/baidu-keywords-20261123/06_baidu_keywords.zip`，17,122 字节。

SHA256：`074e14de41a4e3d2fc8be19559378bba9d4af44dcff1147a6bfc0e577bb9282f`。

[artifact.json](artifact.json) 记录最终包清单、CRC、校验和及与当前源码逐字节一致结果。该包为试运行交付，未判定通过完整业务验收。

## 2. 测试证据

环境：本机 Windows 11，既有 Python 3.12 环境，Selenium 4.53.0、openpyxl 3.1.5、已安装 Edge；通知策略使用独占临时 PostgreSQL 17.11 容器。均为合成 Excel 和隔离测试数据，不使用真实业务表或浏览器登录会话。

在仓库根目录执行（所有下列命令最终退出码均为 0）：

```powershell
$env:PYTHONUTF8='1'
data/tmp/lan-example-tests/Scripts/python.exe -m pytest tests/integration/test_baidu_task_files.py tests/integration/test_baidu_keyword_package.py -q --junitxml=data/tmp/baidu-keyword-final-tests.xml
```

实际：71 passed，0 failed，0 skipped，38.58 秒。包含 5 项使用真实 Edge 和 CDP 的本地页面集成测试；其他包执行测试仅替换网页外部边界以注入失败，Excel 读取、清单、SDK 结果和包校验保持真实。合成 PNG 夹具只用于文件/编排测试，真实截图尺寸另由浏览器测试检查。

```powershell
$env:PYTHONUTF8='1'
$env:PYTEST_ADDOPTS='-k notification_policy'
apps/backend/.venv/Scripts/python.exe tests/integration/verify_postgres_compatibility.py --evidence-dir data/tmp/baidu-notification-policy-20261123
```

实际：7 passed，103 deselected，0 failed，0 skipped，1 个既有 FastAPI/TestClient 弃用警告，3.12 秒。[notification-policy.log](notification-policy.log) 是实际输出；[notification-policy.json](notification-policy.json) 记录数据库及清理情况。其 command 字段未展开环境变量，实际筛选为上述 `PYTEST_ADDOPTS`，不是全部后端测试通过。覆盖成功开关开/关、检查及准备环境成功不通知、取消/停止不告警、失败仍告警；未发送真实钉钉消息。

```powershell
apps/backend/.venv/Scripts/python.exe -m ruff check --config apps/backend/pyproject.toml examples/baidu_keywords scripts/build_baidu_keyword_package.py tests/integration/test_baidu_task_files.py tests/integration/test_baidu_keyword_package.py
apps/backend/.venv/Scripts/python.exe -m ruff format --check --config apps/backend/pyproject.toml examples/baidu_keywords scripts/build_baidu_keyword_package.py tests/integration/test_baidu_task_files.py tests/integration/test_baidu_keyword_package.py
apps/backend/.venv/Scripts/python.exe -m compileall -q examples/baidu_keywords scripts/build_baidu_keyword_package.py tests/integration/test_baidu_task_files.py tests/integration/test_baidu_keyword_package.py
apps/backend/.venv/Scripts/python.exe -m scripts.build_baidu_keyword_package --destination data/tmp/baidu-keywords-20261123
git diff --check -- docs/README.md scripts/README.md
```

静态检查通过，7 个 Python 文件格式检查通过，编译及打包通过，导航差异无空白错误。Git 提示 scripts/README.md 的既有 CRLF 将按仓库规则转换 LF，不是验证失败。目标目录必须不存在，因此重新打包应指定新目录。

独立只读复核由 `/root/baidu_capture_review` 执行：审查代码、用例、README 参数类型/通知开关及最终制品，另运行同两项测试模块，使用 `PYTHONPATH=D:\codex\autojobs\packages\protocol\src;D:\codex\autojobs`，71 passed，0 failed，0 skipped，28.31 秒，退出码 0。不将复跑计成额外 71 项。

百度真实冒烟：合成无表头 A 列含两个公开关键词，真实浏览器提交第一词后跳转至百度安全验证页。结果为 total=2、completed=0、failed=1、unprocessed=1，脚本退出码 1，未生成成功截图，保留失败清单及摘要，见 [baidu-live-failure.json](baidu-live-failure.json)。诊断图位于 `data/tmp/baidu-keywords-live-20261123/search-diagnostic.png`。未尝试绕过验证码；本地页面测试不能替代百度成功实测。

## 3. 问题与风险

- **P1 已修复**：部分 Excel 导出文件尺寸元数据低报会漏后续行。修复前新增 A/B/AA 三项回归真实失败，调用 `reset_dimensions()` 后文件模块 56 项通过，最终联合与独立回归均通过。
- **P2 已修复**：包含“百度安全验证”的正常查询标题可能误判。改为精确匹配验证页标题，真实本地浏览器回归包含该关键词，通过。
- 本轮已审查代码范围无未关闭 P0/P1。真实百度成功链路仍受外部验证码阻断；这是当前业务验收阻塞，不能以失败处理正确替代业务成功。
- 目标 Windows 10 执行电脑、真实 Excel、百度页面/网络差异、真实钉钉收件、锁屏/重启未验证。没有性能基准测试，只验证输入规模/截图像素上限和停止边界；没有操作生产环境或验证云端部署。
- 本轮未改 API、权限、数据库、并发调度、缓存及消息公共能力，相关迁移/事务/权限/UI 构建回归不适用；不据此宣称整个平台通过测试。文件重复运行保护、写入失败及部分恢复适用于本任务，已经覆盖。
- 输出留在执行电脑，不自动上传中台或钉钉。原 Excel 不改写；每轮排他创建目录，失败保留已完成结果，人工可按 start_row 继续。停用或移除新增任务即可回滚接入，不改旧任务、不自动删除用户输出。

现场验证步骤：先在执行电脑创建可写输出目录，准备含 2 个允许公开搜索的无表头关键词 XLSX；中台上传 ZIP，配置 input_file/output_dir、列字母和起始行；检查/准备环境后运行。预期产生 2 张对应整页图、CSV 和 JSON，完成数为 2；有验证码时预期明确失败并保留清单。配置并启用中台机器人，勾选“成功时也发送通知”，新发起成功运行，再核对通知记录与群内收件。后两项成功证据当前均未取得。

## 4. 质量状态

| 状态项 | 当前结果 |
| --- | --- |
| Codex 开发完成 | 是，独立任务包、参数、输出、通知接入说明已完成 |
| 测试计划/用例已生成 | 是，plan.json 与两项自动化模块 |
| 自动化测试已执行 | 是，71 项脚本测试与 7 项选择性通知回归通过 |
| 人工验证已执行 | 否；AI 浏览器/日志检查不算人工验收 |
| 剩余未验证项 | 百度成功链路、真实钉钉、目标执行电脑及真实数据 |
| 独立复核通过 | 代码/隔离测试/制品范围通过；未认可外部业务验收通过 |
| CI 通过 | 未执行 |
| 开发最终确认 | 等待用户确认 |
| 人工代码评审通过 | 未执行 |
| 允许发布 | 未确认；仅交付试运行包，不判定生产可发布 |

AI 自检：代码和本地隔离测试通过；**完整业务验收阻断**，需取得百度成功截图及真实钉钉收件证据。下一门禁为目标电脑试运行、人工专项复核及用户验收。

**Codex 自检通过不等于开发自测确认、人工代码评审、CI 验证或发布审批通过。**
