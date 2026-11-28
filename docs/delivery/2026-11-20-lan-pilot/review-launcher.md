# 执行端分发与启动器独立复核

复核日期：2026-11-20。角色：独立复核 agent；本复核未修改被审代码。范围：`scripts/build_lan_agent_bundle.py`、`scripts/lan_agent_bundle/` 及直接用例 `tests/integration/test_lan_bundle.py`。本记录保留初轮失败，并追加修复后的真实独立复验。

## 已完成的代码核对

- 分发构建器只复制明确的运行 wheel、启动器模板、HTTPS 来源配置及公共 CA；不复制原电脑 state、DPAPI 身份和 CA 私钥。拒绝重复发行包、敏感来源字段、已有交付目录覆盖。
- ZIP 内部有文件 SHA256 清单，外部另给 ZIP 校验；这些校验用于传输完整性，不等同于发布者数字签名。
- 三个 CMD 固定调用 Windows PowerShell 5.1；四个 PS1 均具 UTF-8 BOM，检查确认前三字节为 239,187,191。路径参数采用引用，启动进程明确 `WindowStyle Hidden`。
- 安装要求 64 位 Python 3.12，创建包内独立 venv，pip 使用 no-index、require-hashes 和 only-binary。成功标记仅在依赖安装与 pip check 通过后写入。
- 重复启动使用文件锁及进程身份记录，身份核对 PID、创建时间、可执行路径，避免 PID 复用时误操作。
- 停止前查真实账本全部排队及运行状态，未依赖只显示最近 50 条的状态窗口；停止助手进一步验证 worker 是所属子进程，并只向该独立控制台发送 SIGINT。未发现按进程名结束浏览器/Python 或直接强杀用户执行端的代码。
- 正常关闭后保留身份和账本；启动时 30 秒内必须核实中台连接，超时提示不宣称已连接。

## 独立执行证据（初轮，修复前）

环境：本机 Windows 11，项目 backend venv Python 3.12.7；测试显式使用系统 Windows PowerShell 5.1。命令：

```powershell
apps/backend/.venv/Scripts/python.exe -m pytest tests/integration/test_lan_bundle.py -v --junitxml=data/tmp/lan-delivery/bundle-independent-tests.xml
```

实际退出码 1；19 passed、2 failed、0 skipped，94.87s。测试只使用临时目录、合成 wheel/证书及自有控制台探针，不连接业务中台。收到主 agent 暂停重复长测的指示后没有再追加用例；该次进程随后自行结束。

| 编号 | 等级与问题 | 证据/影响 | 当前状态 |
| --- | --- | --- | --- |
| LAN-R01 | P1：PowerShell 环境下 Get-FileHash 无法加载 | `test_powershell_verifies_bundle_and_detects_tampering` 在未篡改的交付包校验时失败；`common.ps1` 调用 Get-FileHash 报 CommandNotFoundException，阻止首次启动。失败命令显式为 Windows PowerShell 5.1。 | 已修复并独立复验关闭，见下一节 |
| LAN-R02 | P2：隐藏控制台用例的父进程管道等待超时 | `test_hidden_console_identity_busy_refusal_and_graceful_stop` 在启动探针的 PowerShell communicate 阶段超时 30 秒；直到子进程退出才结束整轮。初轮不足以断言生产停止助手失败，也未证明正常停止通过。 | 已修复测试边界并独立复验关闭，见下一节 |

原始 XML：`data/tmp/lan-delivery/bundle-independent-tests.xml`。初轮报告不将未执行到的信号停止断言记为通过。

## 修复后的独立复验

重新读取实现，确认 `common.ps1` 改为 .NET SHA256 并在 finally 中释放哈希器/文件流，`start.ps1` 的依赖清单哈希调用同一函数；不再依赖 Get-FileHash 模块加载。测试启动器将 PowerShell stdout/stderr 写入自有临时文件，避免后代继承管道而延迟 EOF；断言没有降低，仍验证错误身份拒绝、排队拒绝和真实 SIGINT 正常退出。

```powershell
$env:PYTHONIOENCODING='utf-8'
apps/backend/.venv/Scripts/python.exe -m pytest tests/integration/test_lan_bundle.py -v -k 'verifies_bundle or hidden_console' --junitxml=data/tmp/lan-delivery/bundle-independent-retest.xml
```

退出码 **0**；**2 passed、19 deselected、0 failed、0 skipped，9.43s**。完整包哈希校验通过，修改公共 CA 后确实拒绝；独立控制台的错误进程身份及忙碌状态确实被拒绝，空闲时正常退出通过。初轮 19 项通过与本轮 2 项修复复验分开记录，不合并宣称一次完整 21 项独立回归。

## 尚需覆盖与质量状态

两个失败用例已独立复验并核对相关新代码。实际完整离线 wheel 安装、配对、重复启动及真实执行端正常停止由主任务的隔离端到端链路补证；本记录的停止验证使用独立控制台信号探针。另机 Windows 10 与实际 LAN 现场验收尚未执行。没有人工代码评审、CI 或发布审批证据。

当前独立复核结论：**此范围有条件通过**，两项发现已修复并复验，无剩余已知 P0/P1；条件是主任务完成真实安装包全链路且目标电脑后续现场验收。Codex 自检或独立 agent 复核不等于开发人员自测确认、人工代码评审、CI 验证或发布审批通过。
