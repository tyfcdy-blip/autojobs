# 局域网试点交付报告

日期：2026-11-20，Asia/Shanghai。规则 AGENTS.md 1.0.0。AI 自检结论：**有条件通过，可进入双机现场验收**。

## 一、任务闭环

模式：全过程开发。等级：L3，涉及设备证书、远程执行和主机网络入口。基准 `179627cfeeae6d3e405dcf7a22f06689ecebad36`，分支 `feat/m1-device-monitoring`。原有未提交修改全部保留，本轮未 commit/push、未改数据库结构或生产配置。

| 需求 / 工作包 | 实现 | 用例 | 结果 / 状态 |
| --- | --- | --- | --- |
| A 设备专用 CA | agent/cloud/tls、credentials、pairing、client、execution、reporter 与 CLI | L01 | 真实 TLS 正常/错 CA/错主机；旧凭据读写兼容，通过 |
| B 解压启动、状态、停止 | scripts/build_lan_agent_bundle.py、lan_agent_bundle/ | L03、L06 | 离线安装、配对、重复启动、后台常驻、优雅停止和原身份重连，通过 |
| C 四个示例 | examples/lan、scripts/build_lan_examples.py | L05 | 网页表单 42、两页 CSV 6 行/55、Excel 3 文件合并6行/55、预期失败，通过默认 Edge 路径 |
| D 本机 HTTPS 入口 | scripts/lan_host.py、start/stop_lan_host.ps1、lan_host_firewall.ps1 | L02、L04 | 192.168.1.5:8443 真实 TLS；仅设备 API；回传真实脚本结果，通过本机链路 |
| 另一台电脑 / 真实群 | 双机操作手册、执行端包、最小防火墙入口 | L07 | 未验证：需用户开放端口、安装执行端并配置机器人 |

当前管理页面 `http://127.0.0.1:5173`，执行端接入 `https://192.168.1.5:8443`。入口仅代理现有设备协议到本机 API，不复制调度或权限实现；没有放开管理 Cookie 或系统 TLS。主机私钥目录 ACL 已实查只授予当前用户；分发包仅含公有 CA。

交付目录 `data/tmp/lan-delivery/`：`AutoJobs-Agent-LAN.zip`、四个 examples ZIP、主机开放/关闭端口快捷文件、操作说明及校验清单。它们被 Git 忽略，不含数据库密码、账号、配对码、设备凭据或证书私钥。执行端面向 Python 3.12 x64，Windows 10 的真实机器兼容性仍待现场验证。示例运行依赖需要联网准备，执行端本体依赖随包离线安装。

## 二、测试证据

计划与矩阵见 [plan.md](plan.md)。真实环境：Windows 11、Python 3.12.7、Windows PowerShell 5.1、PowerShell 7、本机 PostgreSQL；浏览器为可见 Edge。集成使用随机 `autojobs_e2e_*` schema、18001 临时 API、18443 临时 TLS、全新安装目录和合成网页/表格，正常清理测试进程和 schema。没有污染原有任务/设备。

| 实际命令 / 证据 | 退出码 | 结果 |
| --- | --- | --- |
| `apps/agent/.venv/Scripts/python.exe -m pytest apps/agent/tests -q` | 0 | **226 passed，0 failed，0 skipped，58.51s**；测试前停止本机空闲 worker，结束后恢复 |
| `apps/backend/.venv/Scripts/python.exe -m pytest tests/integration/test_lan_host.py tests/integration/test_lan_bundle.py -q` | 0 | **52 passed，0 failed，0 skipped，11.07s**；31入口边界+21启动器；有既有 Starlette 弃用警告 |
| `apps/backend/.venv/Scripts/python.exe tests/integration/verify_lan_pilot.py --host 192.168.1.5 --evidence data/tmp/lan-pilot-verification-02` | 0 | 全链路通过：真实离线安装、TLS配对/心跳/命令/包下载/授权/结果，3次依赖准备，4个脚本，重复启动及停启恢复 |
| `data/tmp/lan-example-tests/Scripts/python.exe -m pytest tests/integration/test_lan_examples.py -q --junitxml=data/tmp/lan-delivery/examples-final-tests.xml` | 0 | 15项正常/异常/非法文件/重复运行/取消/协议测试通过；最终复验另见 XML |
| `apps/backend/.venv/Scripts/ruff.exe check scripts/lan_host.py scripts/build_lan_agent_bundle.py scripts/build_lan_examples.py scripts/lan_agent_bundle/stop_worker.py tests/integration/test_lan_host.py tests/integration/test_lan_bundle.py tests/integration/test_lan_examples.py tests/integration/verify_lan_pilot.py examples/lan` | 0 | 本轮源文件与测试静态检查通过 |
| `apps/backend/.venv/Scripts/python.exe -m mypy scripts/lan_host.py` | 0 | 主机入口类型检查通过；执行端 Mypy 28 文件由 TLS 子任务验证通过 |
| `uv build --wheel --out-dir data/tmp/lan-wheelhouse apps/agent`，以及 `packages/protocol` | 0 | agent 0.2.0 / protocol 0.1.0 wheel 构建成功，其他14个运行依赖按现有锁与哈希下载 |
| `apps/backend/.venv/Scripts/python.exe scripts/build_lan_agent_bundle.py --wheelhouse data/tmp/lan-wheelhouse --ca-file data/tmp/lan-host/root-ca.pem --server-url https://192.168.1.5:8443 --destination data/tmp/lan-delivery/AutoJobs-Agent-LAN` | 0 | 最终离线执行端包及 SHA256 清单构建成功 |
| `pwsh -NoProfile -File scripts/stop_lan_host.ps1`，随后 `scripts/start_lan_host.ps1` | 0 | 已实际停止并重启本项目入口；证书保留、TLS健康检查通过 |
| `pwsh -NoProfile -File scripts/stop_local.ps1`，随后 `scripts/start_local.ps1` | 0 | 恢复原本机中台与 worker；管理页200、worker在线/空闲、心跳及任务通道连接成功 |
| `git diff --check` | 0 | 无空白错误；仅既有换行转换提示，无范围外回退 |

端到端结果保存在 `data/tmp/lan-pilot-verification-02/results.json`，四个 `*.result.json` 保存实际结果/日志；`01-offline-install.log` 显示16个wheel安装完成并通过pip check，`04-stop.log`/`05-restart.log`/`06-stop.log` 保存真实优雅退出和重连证据。首轮无交互试验不等于人工输入；配对码经测试子进程 stdin 交给 SDK，没写入日志/安装包。最终包与已测包的代码、wheel一致，仅 URL/公有CA是实际8443入口。

前端及后端业务没有改码，本轮通过真实 API/Windows 集成回归；未重复前轮 UI 端到端或生产容量压测。10秒请求接收上限故障注入与32并发入口配置不等于容量认证。数据备份/迁移沿用前轮证据，本轮没有数据模型变更；现场防火墙增删及真实跨机恢复不冒充已通过。

## 三、问题与风险

| 等级 / 问题 | 处理与复验 |
| --- | --- |
| P1 Windows PowerShell 某环境不能加载 Get-FileHash，阻止首次启动 | 改为同一.NET SHA256函数；21项全回归及独立2项复验关闭 |
| P2 首次无交互配对等待；测试后台进程继承输出管道 | 启动器明确拒绝重定向输入；测试使用文件日志并有界等待/清理；首轮verification-01退出1，verification-02完整通过，未降低断言 |
| P2 HTTP上游编码、异常流关闭、慢请求占用、旧地址规则无法删除 | 四项已修复；独立31项通过，真实默认10秒返回408、上游0调用；见主机复核报告 |
| P2 Chrome备用驱动清单超时 | 未关闭TLS或改动浏览器；默认Edge通过，Chrome两项失败保留，不能声称Chrome兼容性通过 |
| 未验证：另一台Windows机器、人工配对输入、锁屏/整机重启、真实防火墙、钉钉送达 | 交付可执行步骤与预期结果，用户现场验收；当前没有Webhook，不发送真实消息 |

没有剩余已知 P0/P1。示例输出只回传摘要/路径，实际文件保留在执行电脑；首轮任务依赖/浏览器驱动下载需要网络。当前IP变化或90天证书过期需更新包/重新配对。新CA设备不支持降级到不认识CA字段的旧版；旧的无CA凭据保持兼容。当前包未设置开机自启动。

回滚：暂停计划并清空在途任务后，使用包内停止入口；停止本次HTTPS进程、移除本次命名防火墙规则；保留设备身份和账本，不触碰原有数据库/账号。自动审批曾拒绝临时拼接的单独worker恢复命令；未重试该命令，改用项目现有、具有进程身份检查的整套停止/启动入口成功恢复。

## 四、质量状态

| 项目 | 状态 |
| --- | --- |
| Codex 开发完成 | 是，本机可交付范围完成 |
| 测试计划/用例已生成 | 是，L01–L07及专项矩阵 |
| 自动化测试已执行 | 是，证据如上；Chrome备用环境失败明确保留 |
| 人工验证已执行 | 否 |
| 剩余未验证项 | 跨机、Win10、管理员防火墙、人工配对输入、锁屏重启、真实钉钉 |
| 独立复核通过 | 当前实现范围有条件通过，见 [主机复核](review-host.md) / [启动器复核](review-launcher.md)；整合真实链路已补证 |
| CI 通过 | 未执行 |
| 开发最终确认 | 待用户验收 |
| 人工代码评审通过 | 未执行 |
| 允许发布 | 未获得生产发布审批；仅本次已授权局域网试点 |

**Codex 自检通过不等于开发自测确认、人工代码评审、CI 验证或发布审批通过。** 下一门禁为用户双机安装与最终验收，钉钉配置后继续验证真实送达。
