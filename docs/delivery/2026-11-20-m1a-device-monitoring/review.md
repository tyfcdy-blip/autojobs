# M1A 独立 AI 代码复核

日期：2026-11-20，Asia/Shanghai。审查模式：独立审查；等级 L3。审查者为未参与本轮实现的独立子 agent。基准 `179627cfeeae6d3e405dcf7a22f06689ecebad36`，分支 `feat/m1-device-monitoring`；审查对象为工作区修改，不是已提交或已运行 CI 的版本。除本记录外未修改实现，未 commit/push/部署。

## 范围与方法

已实际阅读根 AGENTS、M1A 计划/接口契约、后端路由/认证/边界/模型/迁移/设备事务、执行端凭据/网络/状态/报告器和 runtime/status 差异、共享协议、对应测试，以及前端请求/轮询/会话/总览/详情/状态/配对/撤销/登录组件与测试。前端组件修复已独立复验，浏览器闭环由主 agent 执行并单列证据。

主要复核：会话与设备身份分离；无默认密码；Argon2 与随机秘密摘要；Origin/CSRF/JSON 输入与安全错误；并发单次配对、撤销与心跳同一行锁；重复 ACK 不刷新在线；失联保留活动；DPAPI 当前用户加密、原子保存序号；拒绝重定向与非 loopback 明文地址；联网只在机器锁成功后启动且不等待网络才监督任务。

另只读检查 `apps/frontend/e2e/`、Playwright 配置和 `tests/integration/` 夹具：使用真实 PostgreSQL、HTTP API、DPAPI 和独立 worker 进程，没有用 Mock 替换这条核心闭环；随机 schema/临时目录与自己持有的进程句柄界定清理范围。主动截图在配对码关闭后生成并遮罩主机名。已建议把配对码正则断言改为布尔断言，避免失败输出秘密；主 agent 已修改。自动 DOM 失败快照已通过锁定 Playwright1.65.1 的 `PLAYWRIGHT_NO_COPY_PROMPT` 禁用（实际阅读其 `lib/index.js` 确认该变量会提前返回快照生成），追踪、视频和自动截图均关闭。真实端到端的执行结果由主 agent 提供，审查者没有并发占用同一机器锁执行。

## 发现与修复追踪

| 编号 | 等级 | 发现和影响 | 位置（初次审查） | 状态 |
| --- | --- | --- | --- | --- |
| RV01 | P2 | 请求尚未到服务端即发生网络失败时，报告器无期限保留旧快照；断网期间本地从空闲变忙碌，重连第一次成功发送的仍是旧 `active_run=null`，服务端按此刻接收时间短暂显示在线/空闲。下一轮才显示忙碌。与已提交心跳的 ACK 幂等是两种情况。 | `apps/agent/src/autojobs_agent/cloud/reporter.py:62`、`:147`、`:166` | 已修复；独立复验通过，关闭 |
| RV02 | P2 | 登录表单用户名最大80、密码最大1024，与后端32/128和用户名格式不一致；页面允许无效数据进入提交后才收到422。修复时另发现 HTML pattern 的 `v` 标记要求转义字符类内的连字符，已一起修复。 | `apps/frontend/src/components/LoginPage.vue:33`、`:35` | 已修复；独立组件复验通过，关闭 |
| RV03 | P3 | 撤销提示只说重新生成配对码即可再次接入，实际同一状态目录保留旧 DPAPI 凭据并拒绝重配，应指向保留诊断和执行端恢复步骤。 | `apps/frontend/src/components/RevokeDialog.vue` | 已补保留旧凭据/诊断与按恢复说明处理提示；独立组件复验通过，关闭 |
| RV04 | P1 | Windows 目标文件的读/路径解析句柄与原子 `os.replace` 冲突；新报告器/本机状态读取与 worker 心跳写入并发，可使 `_heartbeat` 抛 PermissionError，进而终止 worker。底层冲突已独立稳定复现；不能将此自动视为全部 E2E 偶现的唯一原因。 | `apps/agent/src/autojobs_agent/contracts.py:88`、`apps/agent/src/autojobs_agent/runtime.py:48`、`:68`（初次审查位置） | 已修复；独立线程/跨进程压力和定向回归通过，关闭 |
| RV05 | P2 | 测试夹具清理先停止 worker 再停止 API，若前一步失败，后一步不会执行；taskkill 与子进程自然退出竞争时也可能误判清理失败。 | `tests/integration/m1a_fixture.py` 的 `stop_process/close` | 已改为 finally 必须尝试 API 清理；只容忍经 poll 确认已退出的 taskkill 竞争，真正失败仍抛错；独立3例复验通过，关闭 |

RV01 独立复现使用真实 `DeviceReporter`、真实 DPAPI 和实际序号保存；仅用 `httpx.MockTransport` 隔离断网，用 `unittest.mock.patch` 切换本机观测输入，不执行业务任务、不使用机器锁。步骤：第一轮输入 worker在线/无活动→HTTP ConnectTimeout；本机输入改为 running；连续调用两次报告。实际输出为 `first_recovery_active_run=null`、`next_active_run={state:running}`、恢复序号1。修复要求是重新核实服务端序号、采集当前状态并使用更大序号，不能把同一序号的内容偷偷改写。此复现证明报告器的积压快照问题，不冒充实际网络故障端到端证明。

RV01 修复后独立复验：错误处理清除待发送快照并使身份同步失效；下一轮 `/self` 后使用本地/服务端较大序号加一，再读取当前本机状态。按原复现条件执行后台实际错误处理，输出 `fresh_on_first_recovery=true`、序号 `[1,2]`；第一次恢复即为 running。另重跑报告器不占机器锁的10个用例全部通过，包含请求未收、丢 ACK、凭据损坏、磁盘失败、撤销和退出后迟到响应；2个机器锁用例主动 deselect 交主线独占执行，不视为本审查通过证据。

RV04 独立复现命令：在 `apps/agent` 通过 PowerShell here-string 管道执行 `uv run --frozen --extra desktop python -`，使用 `tempfile.TemporaryDirectory(prefix='autojobs-review-atomic-')`、真实 `atomic_json` 和 `read_json_file`。先在 `with path.open('rb'):` 内调用 `atomic_json`，实际 `PermissionError/WinError5`；然后4个线程连续调用 `read_json_file(path, limit=8192)`，主线程500次 `atomic_json(path, synthetic_worker_state)`。实际1.5秒，写入368/500次失败 `PermissionError/WinError5`，读取4054成功、78次 PermissionError。没有修改原语、没有模拟文件错误、没有获取机器锁或启动业务任务；退出后临时目录清理。不能以此证据直接宣布所有 E2E 偶现问题均已归因。

RV04 第一轮只改共享删除读句柄的方案未通过：相同500轮写仍345次 WinError5；拆分实验确认直接共享读、路径 `resolve()` 均仍能导致替换失败，而仅 `is_file/lstat` 的各500轮均无失败。该方案已移除，没有保留表面通过。最终使用按词法规范绝对路径摘要命名的专用 Windows mutex，包含目标路径校验/解析、读取或原子替换，等待上限1秒；与任务机器锁分开，允许同线程嵌套，异常也释放句柄。注册凭据及连接状态路径的旁路解析一并纳入对应锁，网络、DPAPI 和 JSON解析在锁外。不会吞掉真正的文件错误。

最终独立复验：4读取线程+500次写入，500成功/0写失败，2004次读取/0失败，2.031秒；3个独立 Python 读取进程+500次写入，500成功/0失败，分别读取1530、821、499次且全部完整，2.875秒。父进程持锁时子进程按100ms上限等待，实测0.125秒后安全失败，没有进入临界区。随后快照、DPAPI和报告器18个非机器锁用例全通过；真实 Windows worker/浏览器端到端最终结果仍由主 agent 单列，不由这组微型压力测试推测。

可重复最终4线程复验（工作目录 `apps/agent`，不使用机器锁，不访问生产数据）：

```powershell
@'
import tempfile, threading, json, time
from pathlib import Path
from collections import Counter
from autojobs_agent.runtime import atomic_json
from autojobs_agent.contracts import read_json_file
with tempfile.TemporaryDirectory(prefix='autojobs-review-atomic-') as folder:
    path = Path(folder) / 'worker.json'
    atomic_json(path, {'online': True, 'pid': 1, 'last_seen_at': time.time()})
    stop = threading.Event()
    failures, reads = Counter(), Counter()
    def reader():
        while not stop.is_set():
            try:
                observed = read_json_file(path, limit=8192)
                assert set(observed) == {'online', 'pid', 'last_seen_at'}
                reads['ok'] += 1
            except Exception as error:
                reads[type(error).__name__] += 1
    threads = [threading.Thread(target=reader) for _ in range(4)]
    for thread in threads: thread.start()
    try:
        for count in range(500):
            try:
                atomic_json(path, {'online': True, 'pid': count, 'last_seen_at': time.time()})
            except OSError as error:
                failures[type(error).__name__] += 1
    finally:
        stop.set()
        for thread in threads: thread.join()
    print(json.dumps({'write_failures': dict(failures), 'reads': dict(reads)}))
    assert not failures and set(reads) == {'ok'}
'@ | uv run --frozen --extra desktop python -
```

## 独立执行证据

以下均为审查者实际重新执行，非转述实现者结果。平台为当前 Windows 11、Python3.12.7，本机 PostgreSQL17.12；测试使用随机临时 schema 和合成凭据。

| 工作目录 / 命令 | 结果 |
| --- | --- |
| `apps/backend`：通过进程环境从被忽略的本地配置读取 `AUTOJOBS_TEST_DATABASE_URL`，`uv run --frozen python -` 启动 `[sys.executable, '-m', 'pytest', '-q']` | 退出0；31通过、0失败、0跳过，5.93秒；1项 Starlette/httpx 弃用警告 |
| `apps/backend`：`uv run --frozen ruff check src tests` | 退出0 |
| `apps/backend`：`uv run --frozen ruff format --check src tests` | 退出0；26文件 |
| `apps/backend`：`uv run --frozen mypy src` | 退出0；19源文件 |
| `packages/protocol`：`uv run --frozen pytest -q` | 退出0；28通过、0失败、0跳过，0.12秒 |
| `packages/protocol`：`uv run --frozen ruff check src tests`、`uv run --frozen mypy src` | 均退出0；mypy2文件 |
| `apps/agent`：`uv run --frozen --extra desktop pytest tests/test_cloud_client.py tests/test_cloud_credentials.py -q` | 退出0；30通过、0失败、0跳过，0.67秒；含真实 DPAPI，未占机器锁 |
| `apps/agent`：`uv run --frozen --extra desktop pytest tests/test_cloud_reporter.py -k 'not failed_machine_lock and not network_block' -q` | 退出0；10通过、0失败、0跳过、2 deselected，1.56秒；RV01 修复后独立复验 |
| `apps/agent`：`uv run --frozen --extra desktop ruff check src/autojobs_agent/cloud tests/test_cloud_reporter.py` | 退出0 |
| `apps/frontend`：`pnpm test` | 退出0；3文件、25通过、0失败、0跳过，0.923秒；包含登录约束/HTML pattern `v`、撤销提示、请求取消与旧响应保护 |
| `apps/frontend`：`pnpm typecheck` | 退出0 |
| `apps/agent`：`uv run --frozen --extra desktop pytest tests/test_windows_snapshot.py tests/test_cloud_credentials.py tests/test_cloud_reporter.py -k 'not failed_machine_lock and not network_block' -q` | 退出0；18通过、0失败、0跳过、2 deselected，2.72秒；RV04最终修复后 |
| `apps/agent`：`uv run --frozen --extra desktop ruff check src tests`、`uv run --frozen --extra desktop mypy src/autojobs_agent` | 均退出0；mypy24源文件；RV04最终修复后 |
| 根目录：`uv run --project apps/backend --frozen pytest tests/integration/test_m1a_fixture_cleanup.py -q` | 退出0；3通过、0失败、0跳过，0.89秒；RV05独立增量复验，仅Mock进程终止边界 |
| 根目录：`git diff --check` | 退出0；存在既有换行转换提示，不影响本次差异检查 |

## 最终增量复核

再次只读检查了 `m1a_fixture.py`、`agent_probe.py`、浏览器夹具/spec、最终轮询清理和窄屏样式：

- `taskkill /PID ... /T /F` 只接收夹具本身仍持有的 `Popen.pid`，先检查 `poll()`；未按进程名或全机枚举终止其他 Python。实际读取当前 Python 的 `_internal_poll`，确认未释放 `Popen` 的 Win32进程句柄。Microsoft [PROCESS_INFORMATION 文档](https://learn.microsoft.com/en-us/windows/win32/api/processthreadsapi/ns-processthreadsapi-process_information)说明进程标识在全部句柄关闭、对象释放前不会重用，因此这里没有将已复用的根PID误当自有进程的问题。子树终止是测试专用的强停故障注入，不是新增生产远程停止能力。
- 执行端子进程使用 `stdin=DEVNULL`，每次启动使用独立临时日志；诊断只返回 PID、父PID、创建时间、状态和退出码，不返回命令行、环境或原始日志。保存到忽略目录的诊断先遮罩长令牌及合成密码。生产代码中没有遗留 faulthandler 注入。
- 数据库连接限制为本地开发54329端口和 `autojobs_dev`；schema 名由固定前缀与随机UUID组成，清理仅指向本次创建的 schema。文件清理由本次 `TemporaryDirectory` 管理，进程只来自本次 Popen。
- 前端轮询在一组请求部分失败时取消剩余请求，未改变已有旧响应保护。窄屏保留表格内部横向滚动，表头相对定位约束辅助文本；不会把整页撑宽，也未隐藏详情或撤销入口。已实际查看 `verification/narrow-detail.png`，布局与源代码一致。该视觉图为明确标注的合成HTTP边界证据，不冒充真实集成截图。

主 agent 在最终增量复核期间报告：移除临时诊断后的真实 E2E 再次通过（测试54.1秒、总58.8秒），agent189通过/0跳过、前端26通过和类型/构建通过、后端与备份恢复合计32通过。上述最终全量计数由主 agent 实际执行并在整合报告列出；本审查没有重复运行或把它们记作自己的独立执行。这里只独立重跑新增清理边界3例。

## 尚未独立验证与质量状态

未独立重复浏览器全链路或完整 Windows 全机互斥回归，避免与主线测试相互干扰；主 agent 已反馈最终复跑通过，具体计数和完整证据以整合报告为准。未进行真实 Win10 双机、真实 TLS/反向代理、长期容量、生产恢复、人工评审、CI 或发布审批。微型压力仅证明本机协作读写边界，不承诺生产吞吐或排除外部程序持锁/磁盘故障。

最终独立代码复核结论：**有条件通过**。发现的1项P1、3项P2、1项P3均已修复并独立复验关闭；已审查范围无未关闭 P0/P1。最终增量没有留下未关闭的代码审查缺陷。独立 AI 复核已执行并通过当前代码范围，系统最终全链路与全量回归由主 agent 整合；不能以本记录替代这些门禁。人工代码评审未执行；CI未执行；开发人员最终确认未取得；允许生产发布：否。

Codex 自检通过不等于开发自测确认、人工代码评审、CI 验证或发布审批通过。
