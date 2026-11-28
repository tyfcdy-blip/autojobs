# 局域网示例包验证记录

日期：2026-11-20。模式：全过程开发。范围：新增演示包及其构建和测试，不修改平台公共协议。基准：`feat/m1-device-monitoring` / `179627cfeeae6d3e405dcf7a22f06689ecebad36`，保留原工作区未提交改动；本工作未 commit 或 push。

## 实际环境与结果

Windows 11，独立 venv `data/tmp/lan-example-tests`，Python 3.12.7，pytest 9.2.0，Selenium 4.53.0，openpyxl 3.1.5。默认浏览器为本机 Edge 140.0.3485.66。所有成功测试直接执行构建后解压的包；没有 Mock 页面点击、翻页、文件读取、合并或 SDK 写入。

| 证据命令（仓库根目录） | 退出码 | 实际结果 |
| --- | --- | --- |
| `uv venv --python apps/backend/.venv/Scripts/python.exe data/tmp/lan-example-tests` | 0 | 创建独立 Python 3.12 环境 |
| `uv pip install --python data/tmp/lan-example-tests/Scripts/python.exe selenium==4.53.0 openpyxl==3.1.5 pytest -e packages/protocol` | 0 | 30 个包安装成功，未改变平台环境 |
| `apps/backend/.venv/Scripts/ruff.exe check --config apps/backend/pyproject.toml examples/lan scripts/build_lan_examples.py tests/integration/test_lan_examples.py` | 0 | 静态检查通过；初轮发现导入排序和循环闭包绑定，修复后复验通过 |
| `data/tmp/lan-example-tests/Scripts/python.exe -m compileall -q examples/lan scripts/build_lan_examples.py tests/integration/test_lan_examples.py` | 0 | 编译通过 |
| `data/tmp/lan-example-tests/Scripts/python.exe -m pytest tests/integration/test_lan_examples.py -v --junitxml=data/tmp/lan-delivery/examples-tests.xml` | 0 | 定稿前回归：15 passed，0 failed，0 skipped，20.50s |
| `$env:AUTOJOBS_DEMO_HEADLESS='0'; data/tmp/lan-example-tests/Scripts/python.exe -m pytest tests/integration/test_lan_examples.py -v -k 'browser_form or browser_table' --junitxml=data/tmp/lan-delivery/examples-headed-tests.xml` | 0 | 真实可见 Edge 窗口：2 passed，13 deselected，20.80s |
| `$env:AUTOJOBS_DEMO_BROWSER='chrome'; data/tmp/lan-example-tests/Scripts/python.exe -m pytest tests/integration/test_lan_examples.py -v -k 'browser_form or browser_table' --junitxml=data/tmp/lan-delivery/examples-chrome-tests.xml` | 1 | Chrome 备用路径：2 failed，13 deselected，92.21s；下文记录外部驱动获取原因 |
| `git diff --check -- examples/lan scripts/build_lan_examples.py tests/integration/test_lan_examples.py` | 0 | 现有跟踪差异无空白错误；新增文件另经静态检查 |

环境变量分别在独立 PowerShell 进程中设置，不保留到下一轮。可见窗口测试完成后只新增正常过程日志，最终 15 项回归包含该修改。

## 用例追踪

- LAN-E01：四包协议、入口、required_files 和 SDK 字节一致性，4 项通过。
- LAN-E02：真实表单输入 17 和 25、点击、读取 DOM 42、校验 PNG/JSON 产物，通过。
- LAN-E03：两页真实点击抓取，CSV 6 行、6 个唯一编号、数量合计 55，通过。
- LAN-E04/E07：三个输入 xlsx 合并为 6 行、合计 55、来源列正确；同一包不同运行编号重复执行，两个输出独立保留，通过。
- LAN-E05：受控失败返回 failed、预期错误码和退出码 1，通过。未调用钉钉。
- LAN-E06：无文件、错误表头、仅表头无数据、非整数数量、重复编号、公式输入，6 项均返回 failed 且不生成成功合并文件，通过。
- 停止边界：预先存在取消标记时不运行任务、不创建输出，1 项通过。

## 缺陷及未验证

- P2 / 外部依赖限制：本机 Chrome 157.0.8103.80 对应驱动未能下载。直接执行官方 Selenium Manager，退出 1，明确报错 `known-good-versions-with-downloads.json` 响应读取超时。默认 Edge 已通过；没有关闭 TLS 验证、升级浏览器或硬塞不匹配驱动。Chrome 备用功能本轮**未通过**，不能将其计入兼容性通过。只有 Chrome 的执行电脑须先恢复官方驱动源可达性，再重跑两项浏览器用例。
- Windows 10 目标电脑、跨电脑配对/调度、任务独立环境安装、真实钉钉群送达：本模块测试未验证，由总任务整合和用户现场验收覆盖。
- 这些脚本仅处理合成可信文件，不代表生产数据正确性或任意 Excel 文件安全解析能力。运行产物留在执行电脑，未实现附件上传或下载。
- Selenium Manager 首次下载驱动需要执行电脑能访问官方驱动源；它可能复用有效缓存，本记录不冒充离线首次安装通过。
- 未执行人工验证、人工代码评审、CI、发布或生产部署；本模块代码独立复核由主任务汇总，不能以作者自检冒充独立复核。

AI 自检结论：默认 Edge 联调示例**有条件通过**，条件为目标机配置、跨机调度、真实通知另行验收；Chrome 备用路径保留明确的未通过证据。Codex 自检通过不等于开发自测确认、人工代码评审、CI 验证或发布审批通过。

## 主线整合补证

主线用实际离线安装的执行端，通过独立测试 schema 和真实 HTTPS 入口执行四个包，完成三次任务环境准备，前三个成功、第四个按预期失败；执行端优雅停止/原身份重连通过。证据见 `data/tmp/lan-pilot-verification-02/results.json` 及各轮结果。另一台电脑和真实群仍未验证。

最终统一静态检查发现演示边界的 traceback 打印不符合仓库继承的日志规则，改为命名 logger.exception，仍记录异常并返回失败；测试明确 check=False 以断言非零退出码。最终完整直接脚本复验：`data/tmp/lan-example-tests/Scripts/python.exe -m pytest tests/integration/test_lan_examples.py -q --junitxml=data/tmp/lan-delivery/examples-final-tests.xml`，退出0，15 passed/0 failed/0 skipped，15.41s。此补丁不改变业务结果或对外协议；最终构建包包含该日志修正。
