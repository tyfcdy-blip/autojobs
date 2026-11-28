# 配对输入修复独立复核

日期：2026-11-20，Asia/Shanghai。模式：独立审查。等级：L2。基准分支 `feat/m1-device-monitoring`，Git HEAD `179627cfeeae6d3e405dcf7a22f06689ecebad36`。审查者未修改产品实现、未触发真实设备配对、未停止本机 worker、未操作防火墙；只写本报告和运行临时测试。

## 一、任务闭环与范围

用户两次反馈原控制台输入返回“配对码格式无效”；主机有线网络恢复与用户实际复制内容属于主任务证据。独立审查未获取用户实际配对码，不能断言根因一定是用户输错、粘贴截断或控制字符。

审查范围：`scripts/lan_agent_bundle/pairing_dialog.ps1`、`pair_from_dialog.py`、`start.ps1`、`README.txt`，`scripts/build_lan_agent_bundle.py` 的白名单及 `tests/integration/test_pairing_dialog.py`；兼容回归包含原 `test_lan_bundle.py`。

| 要求 / 用例 | 实现与审查结论 | 状态 |
| --- | --- | --- |
| P01 输入格式与计数 | WinForms TextBox默认遮挡；MaxLength为128而非43；仅严格43位ASCII许可字符可提交；计数按清除外围空白后的内容显示。Python复用共享SecretToken校验，不修改协议 | 自动控件/输入测试通过 |
| P02 取消与清理 | Show-PairingDialog非OK返回null；start.ps1取消分支不调用配对；finally清空TextBox并Dispose表单 | 代码复核通过；独立测试只核对Cancel控件属性，实际窗口取消由主任务另证 |
| P03 输入传递与脱敏 | 配对码经匿名stdin，未拼接到命令行/环境变量/文件；读取不超过1024字节；输出只含状态/设备名或固定错误，不回显输入 | 单元与真实PS→Python管道测试通过 |
| P04 既有身份与TLS | 复用pair_device，沿用CA和DPAPI逻辑；窗口入口不生成第二套设备协议，已有身份分支保持原样 | 代码复核通过；本次独立审查不执行真实配对 |
| P05 打包及旧行为 | 新文件纳入明确模板白名单；原SHA校验、安装锁、离线依赖、状态、进程身份与停止机制保留 | 原21项回归通过；最终新增覆盖测试后的23项和实际微型包覆盖通过，见补证 |
| P06 目标电脑实际连接 | 需要用户使用更新包并由中台观测设备/心跳 | 未验证 |

## 二、独立测试证据

环境：本机Windows、既有Python 3.12执行端环境和Windows PowerShell 5.1。全部输入为合成码；合法输入的配对动作使用受控函数或独立子进程stub，不访问业务中台、不替代真实跨机验收。

| 命令 | 退出码 | 实际结果 |
| --- | --- | --- |
| `apps/agent/.venv/Scripts/python.exe -m pytest tests/integration/test_pairing_dialog.py -q --junitxml=data/tmp/pairing-dialog-independent.xml` | 0 | 最终输入/机器信息分类/原生控件/真实匿名管道：**12 passed、0 failed、0 skipped，3.70s** |
| `apps/backend/.venv/Scripts/python.exe -m pytest tests/integration/test_lan_bundle.py -q --junitxml=data/tmp/pairing-bundle-independent.xml` | 0 | 白名单、哈希/篡改拒绝、敏感文件排除、PS5.1解析/BOM、Python探测、启动锁、停止身份/忙碌/真实控制台信号：**21 passed、0 failed、0 skipped，10.51s** |
| `apps/agent/.venv/Scripts/ruff.exe check scripts/lan_agent_bundle/pair_from_dialog.py tests/integration/test_pairing_dialog.py` | 0 | 静态检查通过 |
| `apps/agent/.venv/Scripts/python.exe -m compileall -q scripts/lan_agent_bundle/pair_from_dialog.py tests/integration/test_pairing_dialog.py` | 0 | 编译通过 |

新增11项首轮独立测试先通过；机器信息错误分类补证后独立重跑12项，以上记录以12项版本为准，不把重复执行累计为不同用例。

## 三、发现、修复与验证边界

- **P2 可诊断性问题，已修复并复验：** 原pair_device把machine_info的ValidationError与配对码错误映射成同一提示，因此仅凭用户截图无法确认究竟哪个字段失败。新入口先验证码形状，再验证机器信息，机器信息失败返回 `MACHINE_INFO_INVALID`，不发起配对且不泄露输入；新增对应测试通过。没有修改旧公共协议或降低格式要求。
- 本范围未发现新P0/P1。取消、子进程45秒等待上限和超时回收逻辑已代码核对；本次独立测试未故障注入超时回收，不能据此宣称该异常实测通过。
- 原生控件测试通过不等于真实远端剪贴板粘贴已通过；它设置控件文本并验证事件、格式、计数和遮挡状态。目标Windows10、用户实际Ctrl+V/右键粘贴、跨机真实身份登记仍待现场验证。
- 微型更新包及旧安装目录覆盖已独立核对，state/.venv哨兵和非补丁文件保持不变，SHA校验通过，见补证。

### 最终微型更新包补证

已只读核对新增 `build_update`：运行wheel、CA、地址及依赖清单变化时拒绝微型更新，仅按模板白名单写入有差异的入口文件和新SHA清单。新增覆盖保留与配置变化拒绝用例后，独立再次运行同一bundle命令，结果为 **23 passed、0 failed、0 skipped，10.88s**，退出0；不把先前21项重复累计。XML为 `data/tmp/pairing-bundle-independent.xml`。

对真实交付文件 `data/tmp/lan-delivery/pairing-update/AutoJobs-Pairing-Fix.zip` 另做独立解包覆盖实验，命令为仓库后端Python执行临时验证脚本，退出0，事实记录于 `data/tmp/pairing-update-independent.json`：

- ZIP为9460字节，SHA256 `6711588cdd451c2a83ca260a9bad3de27e92a02e00d4237c01f5069ff313d052`。
- 恰好6个平级文件：`启动执行端.cmd`、`start.ps1`、`README.txt`、`pairing_dialog.ps1`、`pair_from_dialog.py`、`SHA256SUMS.txt`；没有state、.venv、CA、设备凭据或wheel。
- 把原始ZIP解压到仓库下临时目录，新增合成state身份与.venv哨兵，再覆盖补丁：27个非补丁文件哈希不变，30个清单文件哈希全部匹配。
- 使用真正Windows PowerShell 5.1加载覆盖后的common.ps1，调用 `Test-BundleIntegrity`，退出0且输出 `UPDATE_INTEGRITY_OK`。没有运行真实配对或任务。
- 临时目录在工作区data/tmp下，经绝对路径检查后由夹具清理；原始交付目录与用户安装状态未改动。

## 四、质量状态

| 项目 | 状态 |
| --- | --- |
| Codex开发完成 | 本次审查所见入口实现已完成；整合交付由主任务确认 |
| 测试计划/用例已生成 | 是，见plan.md及本表 |
| 自动化测试已执行 | 是，独立12项、最终23项及真实微型包覆盖检查通过 |
| 人工验证已执行 | 本次审查未执行 |
| 剩余未验证项 | 目标机实际粘贴/配对、子进程超时故障注入；可见窗口交互未验证（主任务报告桌面工具受产品策略阻止） |
| 独立复核通过 | 当前代码范围有条件通过，无已知未关闭P0/P1 |
| CI通过 | 未执行 |
| 开发最终确认 | 待主任务整合及用户验收 |
| 人工代码评审通过 | 未执行 |
| 允许发布 | 本报告不构成发布审批 |

**Codex自检或独立agent复核不等于开发自测确认、人工代码评审、CI验证或发布审批通过。**
