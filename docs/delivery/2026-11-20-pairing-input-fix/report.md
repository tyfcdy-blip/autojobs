# 配对输入修复与复验

2026-11-20，AGENTS.md 1.0.0。模式：修复与复验；等级：L2，涉及启动器与Python输入边界，保持现有鉴权和协议。分支 `feat/m1-device-monitoring`，基准 `179627cfeeae6d3e405dcf7a22f06689ecebad36`；保留原未提交工作，未commit/push。

## 一、任务闭环

已确认两个独立现象：用户操作时主机有线网断开，原192.168.1.5不可用；恢复网线后同地址HTTPS探测成功，既有防火墙规则匹配。用户实际报错是本地ValidationError，发生在请求之前；旧代码把配对码与机器信息校验失败合并成同一句提示，不能据此断言用户输错。

P01/P02：新增 `scripts/lan_agent_bundle/pairing_dialog.ps1` 原生WinForms窗口，默认遮挡、字符数显示、格式提示、标准粘贴、取消；只有43位合法字符可提交。P03/P04：`pair_from_dialog.py`从有界匿名stdin读取并复用既有pair_device，保留DPAPI/TLS与协议；将机器信息异常单独显示，不落盘、不打印、不在参数或环境变量传码。P05：启动器接入窗口，CMD明确STA模式；构建器增加仅启动文件的更新包，只有地址/CA/wheel完全一致时可生成；原state/.venv不在更新范围。

已交付：`data/tmp/lan-delivery/pairing-update/AutoJobs-Pairing-Fix.zip`（9460字节，6文件），同目录提供完整 `AutoJobs-Agent-LAN.zip`。补丁内容为启动CMD、start.ps1、README.txt、窗口脚本、Python输入入口和SHA256SUMS。原完整联调包保留历史原样。

P06另一台电脑真实配对：已由中台真实记录确认通过。2026-11-20 17:02:29（Asia/Shanghai）登记“台式机”，系统 Windows-10-10.0.19045-SP0；17:03:16 心跳序号已递增至4，online=true、worker_online=true、last_active_run=null，在线且空闲。用户随后明确确认覆盖6个更新文件后，新弹窗“显示43位并已成功连接”，完成现场新窗口输入与配对验收。原控制台接收的具体内容仍未知，不推断唯一根因。

## 二、测试证据

计划见 [plan.md](plan.md)，独立复核见 [review.md](review.md)。Windows11/Python3.12.7/WindowsPowerShell5.1，合成43位码，临时目录；没有读取、输出或保存用户实际配对码。未停止本机业务worker、未改数据库/防火墙。

| 命令 / 验证 | 退出码 | 实际结果 |
| --- | --- | --- |
| `apps/agent/.venv/Scripts/python.exe -m pytest tests/integration/test_pairing_dialog.py -q --junitxml=data/tmp/pairing-fix-input-tests.xml` | 0 | 12通过，0失败/跳过；输入边界、错误脱敏、机器信息分类、真实PS→Python匿名管道、默认遮挡与计数/提交/取消属性 |
| `apps/backend/.venv/Scripts/python.exe -m pytest tests/integration/test_lan_bundle.py -q --junitxml=data/tmp/pairing-fix-bundle-tests.xml` | 0 | 23通过，0失败/跳过，10.77s；含原21项与旧目录覆盖保留/拒绝不同地址2项 |
| `apps/agent/.venv/Scripts/ruff.exe check scripts/lan_agent_bundle/pair_from_dialog.py scripts/build_lan_agent_bundle.py tests/integration/test_pairing_dialog.py`，及后端Ruff检查bundle测试 | 0 | 静态检查通过 |
| `apps/agent/.venv/Scripts/python.exe -m mypy --config-file apps/agent/pyproject.toml apps/agent/src scripts/lan_agent_bundle/pair_from_dialog.py` | 0 | 29个源文件通过；先前单独检查暴露TextIO类型和无py.typed上下文，改为显式TextIOWrapper检查并纳入真实源码后通过，没有放宽检查 |
| 完整builder及build_update | 0 | 完整包与6文件更新包生成，CA/地址/16个wheel与旧包保持一致 |
| `apps/backend/.venv/Scripts/python.exe scripts/lan_host.py --directory data/tmp/lan-host probe` | 0 | 用户插回网线后当前192.168.1.5入口健康 |
| 只读查询本机试点devices最新记录（无token字段），两次相隔约30秒 | 0 | 新Windows10“台式机”17:02:29登记；17:02:45及17:03:16持续心跳，最终序号4，worker在线且无活动任务 |

外部配对响应在匿名管道测试中使用受控stub，只隔离无法在本机占用整机互斥的远端配对；测试没有伪造真实配对成功。当前Python、TLS、DPAPI业务核心未改动，沿用前轮真实链路证据，不重复宣称本轮在另一台电脑已成功。

## 三、问题与残余风险

- P2：隐藏控制台输入无法判断实际接收到的字符。新窗口显示数量、严格校验后才允许连接；当前电脑已成功配对，原始无效输入内容与具体触发方式未获取。
- P2：机器信息异常误报配对码格式，新增明确分类并回归通过。
- 可见窗口自动点击未执行：桌面工具未找到由后台测试进程创建的窗口，随后工具明确返回“product policy blocks this app”阻止打开PowerShell交互窗口；没有绕过该限制，隔离预览进程已关闭。后续用户现场操作确认新窗口显示43位且成功连接，补齐人工交互验证；不将该人工反馈冒充自动化UI测试。
- 不更改服务证书、设备身份、数据模型或网络范围。回滚可从旧ZIP恢复对应6个启动器/清单文件；新增加的两入口文件即使留存也不会被旧启动器调用。账本/凭据保持原位。

## 四、质量状态

| 项目 | 状态 |
| --- | --- |
| Codex开发完成 | 是，本轮输入与可诊断性修复完成 |
| 测试计划/用例已生成 | 是，P01–P06 |
| 自动化测试已执行 | 是，12输入+23启动包 |
| 人工验证已执行 | 是，用户确认更新后新弹窗显示43位并成功连接；中台确认Windows10配对和连续心跳 |
| 剩余未验证项 | 45秒超时故障注入；远端脚本执行和钉钉属于后续整体验收 |
| 独立复核通过 | 有条件通过：12项输入、23项启动包独立验证；最终补丁覆盖后27个非补丁文件保持不变、30个清单文件匹配，实际PS完整性校验通过 |
| CI通过 | 未执行 |
| 开发最终确认 | 待用户现场验收 |
| 人工代码评审通过 | 未执行 |
| 允许发布 | 未审批生产发布，仅当前用户授权的本地试点修复 |

AI自检结论：**有条件通过，配对与在线问题已由用户现场反馈和真实中台记录闭环**；其余故障验证和整体验收按上述边界保留。此次人工确认仅覆盖配对，不代表整个平台最终验收。Codex自检通过不等于开发自测确认、人工代码评审、CI验证或发布审批通过。
