# 局域网联调任务包

这些任务只使用随包生成的演示素材；不访问业务网站、不使用已登录的浏览器账户。

| ZIP | 操作 | 预期结果 |
| --- | --- | --- |
| 01_web_form.zip | 打开本地页面、填入两个整数、点击计算、读取结果 | 17 + 25 = 42，输出 JSON 和截图 |
| 02_web_table.zip | 打开本地两页表格、读取数据、点击下一页、输出 CSV | 6 行，数量合计 55 |
| 03_excel_merge.zip | 合并 3 个随包的 Excel 文件 | 6 行，数量合计 55，输出 merged.xlsx |
| 04_expected_failure.zip | 主动返回一条可识别的联调失败 | 状态 failed，错误码 LAN_DEMO_EXPECTED_FAILURE |

在中台分别创建任务并上传 ZIP，选择已配对的执行电脑，运行前先检查和准备环境。浏览器任务默认打开可见窗口，使用系统已安装的 Edge，未安装 Edge 才选 Chrome。建议每个任务最长运行时间设为 5 分钟。首次启动 Selenium Manager 需要联网下载匹配的浏览器驱动；驱动下载失败会返回失败说明，不会跳过证书验证。

产物位于执行电脑**任务解压目录下的 outputs/本轮运行编号/**。运行结果中包含具体绝对路径。当前平台只回传结果和日志，没有附件下载入口；到执行电脑按返回路径查看文件。默认成功不发钉钉通知；第 4 包用于钉钉配置完成后的失败通知验收。

## 构建与测试

在仓库根目录运行 `python scripts/build_lan_examples.py`，输出到 `data/tmp/lan-delivery/examples/`。构建器只依赖标准库；SDK 原样复制自项目，不维护第二份。

自动化测试使用隔离环境 `data/tmp/lan-example-tests/`，执行：

```powershell
uv venv --python apps/backend/.venv/Scripts/python.exe data/tmp/lan-example-tests
uv pip install --python data/tmp/lan-example-tests/Scripts/python.exe selenium==4.53.0 openpyxl==3.1.5 pytest -e packages/protocol
data/tmp/lan-example-tests/Scripts/python.exe -m pytest tests/integration/test_lan_examples.py -v
```

测试设置 `AUTOJOBS_DEMO_HEADLESS=1` 可隐藏测试窗口；包默认不设置此变量，窗口可见。`AUTOJOBS_DEMO_BROWSER=edge|chrome|auto` 只用于选择系统已安装浏览器，默认 auto。脚本在 finally 中关闭本次创建的浏览器，不结束其他浏览器进程。

## 实施及用例计划

范围为新增演示脚本、素材、ZIP 构建器与直接集成测试；不改变平台接口、数据库、调度和权限。使用 Python 3.12、本机浏览器、纯合成数据。所有包须通过共用协议验证，实际脚本进程须写出 SDK 结果；浏览器与 Excel 核心操作不 Mock。

| 用例 | 层级 | 输入及步骤 | 验收 |
| --- | --- | --- | --- |
| LAN-E01 | 包/API 边界 | 构建四包，协议校验、解包 | 入口/依赖正确，SDK 与项目相同 |
| LAN-E02 | 浏览器集成 | 真实浏览器输入并点击 | DOM 结果 42，JSON/截图存在 |
| LAN-E03 | 浏览器集成 | 真实翻页抓取 | CSV 6 行、总数 55、无重复编号 |
| LAN-E04 | 文件集成 | 读取三个真实 xlsx 再合并 | merged.xlsx 6 行、总数 55、来源列正确 |
| LAN-E05 | 异常集成 | 第四包返回预期失败 | 退出非零，failed、明确错误码 |
| LAN-E06 | 异常集成 | 合并输入无文件/表头错误/无数据/非法数量/重复编号 | failed，不生成成功文件 |
| LAN-E07 | 重复运行 | 同包不同运行编号再次执行 | 独立输出，不覆盖上轮结果 |

不适用：生产历史数据迁移、性能压测、账户权限变更。另机 Windows 10、真实平台调度、真实钉钉群送达由整合联调验证；本模块直接执行测试不能代替这些结果。详细实际证据见本目录 `VERIFICATION.md`。

## 第三方依赖

- [Selenium 4.53.0（Apache-2.0，Python >=3.10）](https://pypi.org/project/selenium/4.53.0/)；[Selenium Manager 官方说明](https://www.selenium.dev/documentation/selenium_manager/)。任务执行环境安装此版本，平台共享环境不变。它使用已安装浏览器，必要时下载驱动。
- [openpyxl 3.1.5（MIT，Python >=3.8）](https://pypi.org/project/openpyxl/3.1.5/)。只处理包内自建可信 xlsx；本例不作为任意不可信 Excel 上传解析器。
- ZIP 不内嵌第三方库、驱动和浏览器，仅声明固定直接依赖；传递依赖由平台独立环境安装，当前任务包协议不支持完整传递依赖锁文件。

所有页面与表格为本项目新建演示素材，不使用第三方页面、商标或业务数据。
