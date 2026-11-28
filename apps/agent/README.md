# autojobs Windows 执行端

## 云端应用路径与公共证书（0.4.0）

中台地址支持 `https://ai.muyaju.net/autojobs/` 这样的应用前缀，尾部斜杠会规范化；原根路径地址保持兼容。地址仍禁止账号、查询、片段、编码路径、点段和重复斜杠。注册、心跳、命令、下载、授权及事件上传共用同一个基址，不会把设备凭据转发到重定向目标。

离线打包器 `scripts/build_lan_agent_bundle.py` 的 `--ca-file` 现在可省略：云端公共 HTTPS 证书使用默认可信证书链，随包不包含 LAN 自签 CA；原局域网包仍可显式绑定公共 CA。两种模式都验证证书与主机名。新包通过 `ca_mode` 明确记录模式；旧包无该字段时沿用原自定义 CA 规则。

新云库应将云端包解压到新的固定目录，再使用云中台新配对码登记。先结束原执行端的任务、取消排队并正常停止原执行端；同一台电脑不能同时运行两个 worker。保留原 LAN 目录及设备身份供回退，不把云端包覆盖到旧身份目录。启动器发现地址不同或默认信任包内残留自定义 CA 时会拒绝启动。

包含 Python worker、持久队列/运行账本、环境检查与独立准备、Vue 状态窗口、设备配对与心跳，以及远程包下载、执行授权、停止和结果补传。未配对时保持本地执行；配对后从中台领取任务。定时计划和钉钉投递由中台负责，本机不保存机器人秘密，也不另建第二套定时规则。

开发和本轮试点基线为 Windows 11、Python 3.12（用户确认）；不据此承诺 Windows 10 现场兼容性。本程序执行经维护人员信任的脚本，不是恶意脚本安全沙箱。只结束本轮 Job 内的进程，不按进程名关闭已有浏览器。

## 安装与构建

以下命令从本目录 `apps/agent/` 执行。需本机已有 Python 3.12 和 uv；本机窗口需 WebView2。开发前端需 Node 24.15–24.x、pnpm 11.9.0，锁文件为唯一安装基准。

```powershell
uv sync --frozen --extra desktop
pnpm --dir desktop-ui install --frozen-lockfile
pnpm --dir desktop-ui build
```

执行端自身的 Python 依赖只装到本目录 `.venv`，与中台点击准备的业务任务环境隔离。正式生产发布前仍需人工专项评审、真实业务验收及目标操作系统验证。

共享协议通过 `../../packages/protocol` 本地可编辑依赖安装，需保留仓库结构；单独复制 `apps/agent` 无法完成开发安装。业务脚本 SDK 仍仅依赖标准库。

## 默认参数与执行电脑文件路径（0.3.0）

中台任务保存默认参数，手动运行可以提交完整的本轮参数副本；本地账本冻结这份副本，后续任务编辑不会改变已排队轮次。执行端在本轮目录生成 `parameters.json`（名称到标量值的字典），通过 `AUTOJOBS_PARAMETERS_PATH` 告知脚本；不拼接命令行或 shell。脚本包目录仍是工作目录，原有相对资源行为不变。

业务脚本可复制标准库 SDK，或使用执行端提供的模块：

```python
from pathlib import Path
from autojobs_agent.script_sdk import get_parameters, write_result

parameters = get_parameters()
source = Path(parameters["input_file"])
destination = Path(parameters["output_file"])
destination.write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
write_result("success", "处理完成", {"output_file": str(destination)})
```

以上例子会按脚本逻辑覆盖目标文件；执行端预检本身不会覆盖业务文件。业务脚本应自行约定覆盖、追加、日期命名和内容格式。没有 `AUTOJOBS_PARAMETERS_PATH` 时 SDK 返回空字典；明确提供的文件缺失、格式不符或超过 32 KiB 时报告错误，不静默使用默认值。

在中台将参数类型选为输入文件、输入目录、输出文件或输出目录，路径填写**执行电脑上的绝对路径**。输入须已存在且当前用户可读；输出目录或输出文件的父目录须已存在且可写，不自动创建业务目录。输出目录用随机临时文件测试权限并清理；已有输出文件只获取写句柄，不截断或改内容。符号链接和重解析点不支持。路径检查在独立受控进程执行，10 秒超时即清理并报告失败；缺项时业务脚本不启动，中台运行结果含具体参数名称及原因。

UNC 与映射盘使用运行执行端的 Windows 用户权限；映射盘在其他账号、管理员会话或重新登录后可能不可见。预检只证明检查时的存在与访问权限，不验证表格内容、后续权限变化或业务写入成功。参数和运行记录对管理员可见，请勿用普通参数保存密码或令牌。

兼容与回退：无参数旧任务仍可运行，新版本可读旧账本和配对身份。有参数任务需升级执行端，旧端会由中台明确拦截。升级和回退前应暂停接单并等待/处理所有活动轮次，保留原 `state` 与 `.venv`，不能把带新字段的待执行请求交给 0.2 执行端。回退后先恢复无参数任务配置，再继续运行，不删除历史账本强制重跑。

## 配对中台并上报设备状态

先在中台“执行电脑”创建一次性配对码，停止此电脑上的 worker，然后在交互终端执行。以下地址仅为本机开发示例；中台实际启动地址以服务配置为准。沿用已有的 `--state-dir`，避免另建账本绕过未核实运行。

```powershell
uv run --frozen --extra desktop autojobs-agent --state-dir ../../data/tmp/agent-state-01 pair --server-url http://127.0.0.1:8000
uv run --frozen --extra desktop autojobs-agent --state-dir ../../data/tmp/agent-state-01 serve
```

配对码只通过不回显的交互提示输入，不支持命令行参数或自动退化为回显输入。非 loopback 地址必须使用 HTTPS，地址可包含安全应用路径，不得包含用户名、查询参数或片段。客户端验证 TLS 证书，不使用环境代理，不跟随重定向。

局域网中台使用专用 CA 签发的 HTTPS 证书时，配对时额外指定公共 CA 文件。下面的来源仅为示例，实际地址必须匹配服务端证书中的 IP 或域名：

```powershell
uv run --frozen --extra desktop autojobs-agent --state-dir ../../data/tmp/agent-state-01 pair --server-url https://192.168.1.5:8443 --ca-file ./root-ca.pem
```

`--ca-file` 只接受不超过 16 KiB 的 PEM 公共 CA 证书或 CA 证书链；私钥、普通服务端叶证书、损坏证书和附加文本会拒绝。证书内容随设备身份保存到 DPAPI 凭据，重启后的心跳、命令下载、结果回传和启动授权都使用同一份信任配置，不依赖原 CA 文件仍在原路径。不会安装系统 CA，也不会关闭证书链或主机名校验；未指定 CA 时保留原默认系统/HTTPX 信任行为。已有配对不会被新 CA 覆盖，证书轮换需先核对已有设备记录与运行账本，不要删除账本重配。

`INVALID_CA_FILE` 表示所选公共 CA 文件不可读或不合规；`TLS_CERTIFICATE_INVALID` 表示服务端证书不受该 CA 信任、地址不匹配、证书过期等验证失败，应核对证书与电脑时间，不使用跳过 TLS 验证的方式连接。

兼容与回退：新版本可读取原有不带 CA 的凭据；无专用 CA 时保存的凭据仍保留原 JSON 字段形状。绑定专用 CA 的新凭据不能交给不支持 `--ca-file` 的旧版执行端使用，回退时先停止接单并保留原设备身份、账本和诊断，不删除状态目录后重跑业务。

- `registration.dpapi` 保存设备身份、令牌及已分配心跳序号，使用当前 Windows 用户 DPAPI 加密。需以配对时的 Windows 账号运行；不复制到其他账号或电脑。普通状态文件和命令输出不含令牌或配对码。
- 状态目录已有配对时明确拒绝覆盖，包括中台已撤销的设备。本轮不提供解除配对/删除身份命令；撤销后保留账本与身份诊断，后续再提供经确认的恢复流程。
- 注册超时可能发生在中台已消费配对码之后；本机保存失败也可能留下中台记录。先在中台核实并撤销刚创建的孤立设备，再处理磁盘/权限或重新取得配对码，不反复提交同一码。
- `serve` 取得全机锁后才启动独立心跳线程。默认每 15 秒上报，间隔取中台响应；中台默认 60 秒判定失联。请求连接/读/写/池等待时限分别为 5/10/5/5 秒，每轮最多一次身份查询和一次心跳，失败按间隔重试，不阻塞本机任务的停止和超时。
- 启动及上报失败后核对服务器与本机最大序号，每次新心跳先持久化序号再发送。失败恢复时重新采集本机当前状态，以新序号上报；不补发断网前的旧空闲快照，不重跑业务。同序号的请求内容永不修改，服务端仍支持完全相同请求的幂等确认。401 停止上报并显示撤销。心跳不读取或确认待回传事件。
- 本机窗口/`status` 区分已配对、正在连接、已连接、离线、撤销和异常。关闭 worker 后本机立即显示离线，中台按失联时限更新；离线不代表业务已结束。关闭窗口不影响 worker。
- 健康文件 `cloud-status.json` 只含非秘密的设备名/标识、中台来源、状态、时间与固定错误码。损坏或过期不会继续显示已连接。磁盘完全不可写时无法保存新诊断，旧状态过期后降为离线，原任务账本仍以本地执行逻辑为准。

`status` 的 `cloud.error_code` 可用于定位故障，不需要输出令牌或完整响应：`CREDENTIAL_READ_FAILED` 检查运行账号及凭据文件；`CREDENTIAL_WRITE_FAILED` 检查磁盘/权限；`NETWORK_TIMEOUT` / `NETWORK_UNAVAILABLE` 检查网络及中台可达性；`DEVICE_UNAUTHORIZED` 在中台核实撤销记录；`HEARTBEAT_CONFLICT` 会自动重查序号；`LOCAL_REPORT_FAILED` 检查本地 `worker`/账本是否可读及协议字段，保留现场后复现；`CONNECTION_STATE_INVALID` 表示非秘密状态文件损坏。上述错误均不会被当作业务任务成功或失败。

## 可直接运行的本地示例

以下首次执行会在项目忽略的 `data/tmp/` 生成独立测试文件。目标已存在时生成器拒绝覆盖；重复演示请换一个新的目录名。

```powershell
uv run --frozen --extra desktop python examples/create_example.py ../../data/tmp/agent-example-01
uv run --frozen --extra desktop autojobs-agent --state-dir ../../data/tmp/agent-state-01 check ../../data/tmp/agent-example-01/task.json
uv run --frozen --extra desktop autojobs-agent --state-dir ../../data/tmp/agent-state-01 submit ../../data/tmp/agent-example-01/task.json --run-id local-example-001
uv run --frozen --extra desktop autojobs-agent --state-dir ../../data/tmp/agent-state-01 serve --once
uv run --frozen --extra desktop autojobs-agent --state-dir ../../data/tmp/agent-state-01 show local-example-001
uv run --frozen --extra desktop autojobs-agent --state-dir ../../data/tmp/agent-state-01 window
```

预期：示例读取实际生成的两行 CSV，结果为 `succeeded`、`processed_rows: 2`。`serve --once` 完成一轮后退出，因此随后打开窗口时“执行程序离线”是正常状态，历史结果仍在。

要持续运行，在一个终端执行不带 `--once` 的 `serve`，另一个终端打开 `window` 或提交任务。worker 与窗口是两个独立进程；关窗口不退出 worker。当前 M0 **没有托盘及安装器**，关闭后可重新执行 `window`；完整托盘/开机启动仍在后续阶段。

```powershell
uv run --frozen --extra desktop autojobs-agent --state-dir ../../data/tmp/agent-state-01 serve
uv run --frozen --extra desktop autojobs-agent --state-dir ../../data/tmp/agent-state-01 stop local-example-001
uv run --frozen --extra desktop autojobs-agent --state-dir ../../data/tmp/agent-state-01 status
```

运行中的停止先给脚本取消标记，超过声明的清理宽限再强制结束本轮 Job。`Ctrl+C` 停止 worker 时也走清理流程。不要为了恢复待核实任务而删除账本或换状态目录重新运行。

## 当前接入协议

任务声明采用 UTF-8 JSON，入口为声明文件所在目录内的相对 `.py` 文件；必须指定 Python 绝对路径和正数排队时限。运行默认 86,400 秒，清理宽限默认 10 秒；这两个时限可在声明覆盖。M0 数值边界为排队/运行不超过一年，清理宽限 0–300 秒。正式中台配置将在后续接口阶段统一。

支持 `requirements`（PEP 508 包名/版本/marker，当前不支持 extras/直接 URL）、`required_files`（固定文件）、`browser_executable`（仅检查路径）。环境检查读取目标解释器及包元数据，**不导入业务依赖、不安装、不升级**；浏览器版本、登录状态、锁屏/桌面兼容性会明确列为未验证。

执行端提供 `AUTOJOBS_RUN_ID`、`AUTOJOBS_RESULT_PATH`、`AUTOJOBS_CANCEL_PATH`，并通过受控 `PYTHONPATH` 提供标准库实现的 `autojobs_agent.script_sdk`。脚本可以使用：

```python
from autojobs_agent.script_sdk import cancellation_requested, write_result

write_result("success", "本轮处理完成", {"processed_rows": 2})
```

返回值应取自实际业务，示例仅说明接口。脚本完成清理并退出后，执行端还会确认自有子进程全部结束。没有结果、错误轮次、非法 JSON、成功配非零退出码都不能算成功。结果最大 1 MiB，消息最多 4,096 字符；普通 stdout/stderr 各最多保存 1 MiB，超限继续排空并标记截断。

不继承宿主的无关密钥环境变量；如业务需要认证，须在后续正式配置协议中设计，不把凭据加入示例或命令行。当前固定文件只是检查存在性，不代表已验证所有业务内容及访问权限。

## 账本、恢复与窗口边界

- `journal.sqlite3` 保存请求、状态、结果及待回传事件；事件写入与状态同事务。完整平台会补传云端下发轮次的事件，收到持久化确认后才标记已回传；本地独立提交的轮次没有云端关联，仍保留本地事件。
- 所有 worker 使用固定机器级命名互斥，不因更换状态目录同时运行多个任务。
- 重复相同 `run_id` 与请求不会再执行；同标识不同内容拒绝。新一轮需要新标识。
- worker 意外退出后，未完成记录转为 `reconciling` 并保留占用。M0 不提供无条件解除占用入口；真实进程及业务副作用需核实后再通过后续恢复流程处理。
- `runs/<运行标识摘要>/` 保存结果、两条日志和环境检查，避免 Windows 保留文件名与路径歧义；旧轮次目录不覆盖。
- 窗口仅通过 `get_status()` 读取本地状态，不创建数据库、不接收远程命令。最近记录上限 50，超大结果窗口仅展示标注的摘要，完整结果留在账本。
- 单轮日志有界，但本地总队列、运行保留及磁盘配额尚未实现完整运维策略，不能作为长期生产部署使用。

## 验证命令

```powershell
uv run --frozen --extra desktop ruff check src tests examples
uv run --frozen --extra desktop mypy src/autojobs_agent
uv run --frozen --extra desktop pytest -q
pnpm --dir desktop-ui typecheck
pnpm --dir desktop-ui test
pnpm --dir desktop-ui build
uv build
```

Windows 测试在临时目录启动自有进程；浏览器用独立临时 profile 和本地 HTML，不连接现有用户登录态。真实 WebView2 桥接测试打开隐藏测试窗口并自动关闭，确认 worker 仍继续运行。完整证据与未验证项见 [M0 交付记录](../../docs/delivery/2026-11-19-agent-m0/report.md)，后续步骤见 [Windows 10 现场验收](../../docs/runbooks/windows-agent-m0-acceptance.md)。

前端依赖的许可文本随包保存在 `src/autojobs_agent/THIRD_PARTY_NOTICES.txt`。更新前端依赖时应同步核对许可快照；版本、来源和当前审核边界记录在 M0 交付文档中。

M1A 新增依赖按 `uv.lock` 锁定：HTTPX 0.28.1 / httpcore 1.0.9 / idna 3.20 为 BSD-3-Clause，h11 0.16.0 / anyio 4.16.0 为 MIT，certifi 2026.10.23 为 MPL-2.0；许可证来自本机实际安装的包元数据。本轮未引入第三方项目源码。参考 [HTTPX 超时说明](https://www.python-httpx.org/advanced/timeouts/) 与 [Microsoft DPAPI 文档](https://learn.microsoft.com/en-us/windows/win32/api/dpapi/nf-dpapi-cryptprotectdata)。生产发布前仍需完成整体依赖许可与漏洞评审。

新增测试覆盖真实 Windows DPAPI 往返、密文损坏/写失败、配对拒绝覆盖、地址限制、重定向拒绝、401、超时、序号持久化/重放/冲突恢复、机器锁失败不联网、网络阻塞期间真实任务超时、本机连接状态展示。HTTPX MockTransport 仅隔离中台网络边界；不将其算作真实后端联调，整体证据见 [M1A 交付目录](../../docs/delivery/2026-11-20-m1a-device-monitoring/)。Windows 10、真实 TLS 部署、人工代码评审与发布审批仍未验证。

局域网 CA 用例位于 `tests/test_cloud_tls.py`：用临时目录和真实 loopback TLS 服务覆盖两个客户端的正确 CA、缺 CA、错误 CA 与主机名不匹配，以及旧 DPAPI 凭据兼容、CA 输入校验和全部连接入口接线。一次性测试证书由仓库 `apps/backend/.venv` 已有的 `cryptography` 生成，不加入执行端依赖，不保存生产密钥；缺该测试环境时相关用例明确跳过。配对接线用例只替换机器互斥边界以避免干扰正在运行的本机 worker，原机器锁行为仍由原配对/Windows 测试覆盖。真实 loopback TLS 结果不等于另一台电脑已连通。

主线后续修复：断网恢复重新采集当前快照，避免补发旧空闲；Windows状态JSON及DPAPI密文使用按文件路径的跨进程快照锁，协调读取/路径解析与原子替换，等待最多1秒，异常仍报错。最终完整回归189通过、0失败、0跳过（44.21秒），ruff通过、mypy24文件通过、0.2.0构建成功；真实中台网页/数据库/执行端闭环已通过。具体失败、修复与现场边界以 [M1A总报告](../../docs/delivery/2026-11-20-m1a-device-monitoring/report.md) 为准，下方早期184项记录保留当时事实。

## 完整平台远程执行与环境准备

现有配对后的 `serve` 同时启动独立心跳线程与每 3 秒一次的指令线程。无需另起远程执行进程。命令、包摘要、一次性启动授权和结果协议见 [后端接口契约](../backend/API_CONTRACT.md)。云端和本机都保持同机串行；环境检查/准备也占用同一运行位置。

任务 ZIP 根目录必须有 `autojobs.json`，例如：

```json
{"protocol_version":"0.1","entrypoint":"main.py","requirements":["openpyxl==3.1.5"],"required_files":[],"browser_executable":null}
```

Python 解释器在中台任务设置中指定。包上限 20 MiB、解压上限 100 MiB、最多 1000 个条目；拒绝路径穿越、链接、Windows 保留名、大小写重名、重复 JSON 字段、异常压缩比与损坏文件。单 `.py` 上传由中台封装为无额外依赖的任务包。下载包摘要与声明必须和下发快照一致，分发验证失败会记录失败且不会启动任务。

“检查环境”只读取声明的解释器、依赖包元数据、固定文件与浏览器文件是否存在。“准备环境”用登记的 Python 在本机状态目录 `environments/<运行摘要>/` 新建 venv，安装声明依赖，再复检；成功后的新路径回传中台。不会修改基础 Python 或其他任务已有环境。准备最长 30 分钟，任务设置的更短运行时限仍生效；取消/超时终止本轮自有 Job 进程树。失败目录保留诊断，旧环境不切换。

浏览器本体/驱动版本匹配、Playwright 浏览器资源下载、网站登录状态与锁屏会话仍需相应脚本的环境声明和现场验证；缺浏览器文件会明确报告，准备 Python venv 不意味着自动完成浏览器安装或扫码登录。任务源码的隐含依赖不会凭空推断。受管依赖建议锁定具体版本；从包源安装属于显式点击“准备环境”后的操作。

同一 `run_id` 重传不会重新启动；最终结果和日志尾部（最多 32768 字符）持久化后补传。中台不可达时，已运行脚本继续受本地运行时限监督。授权前网络失败会明确结束为未启动失败，不偷偷重试业务运行。Worker 崩溃后未确认轮次保留“待核实”占用，不自动再次执行。后台连接诊断在 `execution-connection.json`，本机窗口也展示任务连接故障代码；其中不包含令牌。

外部文件查看器或杀毒造成快照替换短暂共享冲突时，会在总计 0.3 秒内有限重试；永久错误仍向上报告，旧快照保留。该修复有故障注入证据，不等于已证明某次历史 PermissionError 的具体来源。

### M1A 回归发现的 Windows 退出证据竞态

2026-11-20 主线全量回归初次为 182 通过、1 失败：`test_unicode_paths_exit_code_and_logs` 只等待入口 `poll()` 非空，紧接着断言 Job 活动数为零，实际仍为 1。专项复现使用真实 `spawn_script`，在临时目录连续创建 120 个 `time.sleep(.01)` 脚本，紧密轮询入口退出后立即读取 Job；120/120 轮观察到入口退出码为 0 而 Job 活动数仍为 1，所有轮次随后在原 5 秒观察上限内归零，前 12 轮的采样归零延迟为 4.1199–7.1428 毫秒。此测量只证明当前 Windows 11 环境的两个内核观测不同步，不用于性能承诺。

[Microsoft ActiveProcesses 文档](https://learn.microsoft.com/en-us/windows/win32/api/winnt/ns-winnt-jobobject_basic_accounting_information) 说明计数在进程退出及引用释放后递减。生产 worker/environment 本就同时要求入口退出与 Job 为空，因此未修改 `poll` 或生产清理语义。测试改为在原 10 秒上限内等待两个证据，同时保留退出码、Job 为零、日志与关闭后状态全部断言；新增 8 轮真实快速退出回归，原有“入口退出但子进程继续运行”用例仍须通过。这是修正测试同步前提，不是固定休眠、放宽断言或忽略残留进程。

修复后在本目录实际复验：`uv run --frozen --extra desktop pytest tests/test_windows_process.py -q` 为 25 通过（5.18 秒）；`uv run --frozen --extra desktop pytest -q` 为 184 通过、0 失败、0 跳过（43.26 秒），两次退出码均为 0。同期 `ruff check src tests examples` 通过，`mypy src/autojobs_agent` 检查 23 个源文件通过；本机 Vue 的 typecheck / 22 项测试 / build 通过，`uv build` 生成 0.2.0 sdist 与 wheel。上述为 Codex 自动化证据，不代表 Windows 10 现场、人工评审、CI 或发布审批通过。
