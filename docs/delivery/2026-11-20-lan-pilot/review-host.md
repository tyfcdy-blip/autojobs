# 局域网主机入口独立复核

日期：2026-11-20。规则：AGENTS.md 1.0.0。模式：独立审查。等级：L3，范围涉及设备 TLS 接入、代理边界和防火墙运维。审查者为 TLS 子任务 agent；未参与下列主机脚本实现，本轮只读复核代码并运行隔离测试，仅写入本报告。

## 1. 任务闭环与范围

基准分支 `feat/m1-device-monitoring`，HEAD `179627cfeeae6d3e405dcf7a22f06689ecebad36`。本轮主机脚本及集成测试为未提交新文件；保留既有所有修改，未提交或回退代码。实际复核以下文件：

- `scripts/lan_host.py`
- `scripts/start_lan_host.ps1`
- `scripts/stop_lan_host.ps1`
- `scripts/lan_host_firewall.ps1`
- `tests/integration/test_lan_host.py`

核对目标：管理 API 不被局域网入口转发、设备请求维持已有 Bearer 鉴权、TLS 私钥只留主机、接收及故障路径有界、上游流可靠释放、停止入口核对进程身份、防火墙回滚不依赖已变化的网络环境。未停止正在服务的主机，未运行机器互斥用例，未新增或删除真实防火墙规则。

首次复核发现 4 项 P2，由主线修复后独立复验：

| 编号 | 原问题与证据 | 最终实现及用例 | 实际结果 / 状态 |
| --- | --- | --- | --- |
| HOST-R01 | 上游默认请求 `gzip, deflate`，下游丢弃编码头仍转发压缩字节；隔离注入返回 200 且 `gzip_bytes_without_encoding=true` | `lan_host.py` 设置 `Accept-Encoding: identity`，非 identity 响应关闭后返回 502；`test_encoded_upstream_response_rejected_and_closed` | 用例通过；P2 关闭 |
| HOST-R02 | 仅用正常响应的后台回调释放资源；隔离上游流抛 `httpx.ReadError` 后 `upstream_closed=false` | `forward_body()` 在 `finally` 中关闭上游响应，保留后台关闭兜底；`test_broken_upstream_stream_always_closed` | 用例通过且关闭证据成立；P2 关闭 |
| HOST-R03 | 容量上限不能限制不结束的请求体，接收没有总时限 | `asyncio.timeout(MAX_REQUEST_SECONDS)` 包围整个读取过程，默认 10 秒，超时返回 408；`test_slow_request_body_has_total_deadline` | 自动化用例通过；另以未缩短的默认值独立测得 10.000 秒、408、上游调用 0 次；P2 关闭 |
| HOST-R04 | `-Remove` 先检查原 IP 仍属于本机及 Python 文件仍存在，地址改变或程序移除后不能清理规则 | 解析合法地址/端口和规则名后，先执行删除分支并返回，再进入新增规则所需的地址/程序检查 | PowerShell AST 解析 0 错误；删除分支 15–19 行，IP 查询从 20 行开始。静态控制流复核通过；P2 关闭，真实管理员删除动作仍未验证 |

原路径隔离、禁止重定向/环境代理、仅 loopback 上游、RFC1918 单地址绑定、请求容量限制、证书生成幂等和不覆盖不完整目录等回归均随 31 项集成测试通过。启动/停止脚本核对 PID、开始时间和可执行路径；复核未发现此次范围内 P0/P1。

## 2. 测试证据

执行环境：当前 Windows 11 主机，后端虚拟环境 Python 3.12.7，PowerShell 7.6.9。用临时证书目录和合成请求；HTTPX `MockTransport` 仅隔离本机上游，不访问生产或业务网站。请求路由、容量校验、超时逻辑和响应释放均运行真实实现。

在仓库根目录实际执行：

```powershell
apps/backend/.venv/Scripts/python.exe -m pytest tests/integration/test_lan_host.py -q
```

退出码 0；**31 通过、0 失败、0 跳过，0.95 秒**。出现 1 项现有 Starlette 测试客户端使用 HTTPX 的弃用警告；未通过更换核心依赖绕过警告。

默认 10 秒接收时限另用以下隔离探针验证，未启动真实监听，也未改变服务配置：

```powershell
@'
import asyncio, json, sys, time
from pathlib import Path
import httpx
from starlette.requests import Request
sys.path.insert(0, str(Path('scripts').resolve()))
from lan_host import create_gateway, MAX_REQUEST_SECONDS
async def verify_deadline():
    outbound = []
    async def unexpected(request):
        outbound.append(True)
        raise AssertionError('unfinished body must not reach upstream')
    app = create_gateway('http://127.0.0.1:8000', transport=httpx.MockTransport(unexpected))
    async def receive():
        await asyncio.Event().wait()
    request = Request({'type': 'http', 'method': 'POST', 'path': '/api/agent/register',
        'headers': [], 'server': ('test', 80), 'scheme': 'https', 'query_string': b'', 'app': app}, receive)
    async with app.router.lifespan_context(app):
        started = time.monotonic()
        response = await asyncio.wait_for(app.routes[0].endpoint(request, 'api/agent/register'), timeout=15)
        elapsed = time.monotonic() - started
    assert response.status_code == 408
    assert json.loads(response.body)['error']['code'] == 'REQUEST_TIMEOUT'
    assert not outbound
    assert MAX_REQUEST_SECONDS == 10
    assert elapsed >= 9.5
    print(json.dumps({'default_timeout_seconds': MAX_REQUEST_SECONDS,
        'observed_seconds': round(elapsed, 3), 'status': response.status_code,
        'upstream_calls': len(outbound)}))
asyncio.run(verify_deadline())
'@ | apps/backend/.venv/Scripts/python.exe -
```

退出码 0，实际输出：`{"default_timeout_seconds": 10, "observed_seconds": 10.0, "status": 408, "upstream_calls": 0}`。此结果仅为当前隔离请求的时限验证，不是吞吐量或并发容量承诺。

防火墙脚本使用 PowerShell `System.Management.Automation.Language.Parser.ParseFile` 做语法与控制流位置检查，未执行脚本。实际结果：`ParserErrors=0, RemoveStart=15, RemoveEnd=19, IpLookup=20, FirewallChanged=false`。本次删除分支在依赖 IP 查询之前结束；真实规则创建/删除需后续由管理员执行验收。

主线补充 UTF-8 BOM 后，本审查重新读取首 3 字节，确认 `EF BB BF`，并调用系统自带 `WindowsPowerShell/v1.0/powershell.exe -NoProfile` 内的 `Parser.ParseFile`，实际输出 `{"PSVersion":"5.1.26100.1591","ParserErrors":0,"Executed":false}`，退出码 0。该证据确认编码及 Windows PowerShell 5.1 语法解析，未执行防火墙操作。

首次复核实际读取当前 `data/tmp/lan-host` 的 ACL，仅观察到当前用户 `JIE\JIE` 的非继承 `FullControl` 允许项。未读取或输出服务端私钥内容。该观察只适用于当前目录，不是对任意其他部署目录权限的保证。

本报告复核时文件 SHA256：

| 文件 | SHA256 |
| --- | --- |
| `scripts/lan_host.py` | `89D55AE375821DF33412D5AC3991CC386A82D89DEC385317EBEF72C31639FEC8` |
| `scripts/start_lan_host.ps1` | `51B123146F98BCA75E7288AD9153A61077FA57DE2C7272EA002F0551C4670637` |
| `scripts/stop_lan_host.ps1` | `B13A4C6A0E194C9DF47EF8FDB655A3B84AC1E4C125AED6E4B80B5800AE3EEAD2` |
| `scripts/lan_host_firewall.ps1` | `9EB0F3F3188C440E1DDAB60DAA7955C6C5CA9881DD3B5F93263EBDE2E73119B9` |
| `tests/integration/test_lan_host.py` | `263423A1E27F57452EB82224F5C4DE9C9411E0BAC45B8142D07005ED7D8EFCD5` |

## 3. 问题、风险与未验证项

4 项 P2 已按上述边界关闭，无本次范围内未关闭 P0/P1。仍有明确验证边界：

- 防火墙真实管理员增删、另一台执行电脑实际可达、真实网线/交换机隔离策略未由本审查执行。
- 未执行服务停止/重启、客户端真实断开连接时的系统级资源观测或并发容量压测；本轮流关闭用例验证的是上游读取异常路径。
- Windows PowerShell 5.1 已确认 UTF-8 BOM 及语法解析；管理员权限下真实规则增删仍未执行，不把解析通过等同于功能运行通过。
- 未做人工专项代码评审、CI、生产部署或发布审批。本机 API 与调度进程保持原状态；未执行可能影响它们的回滚操作。

## 4. 质量状态

| 项目 | 本报告确认状态 |
| --- | --- |
| Codex 开发完成 | 主线 4 项修复在代码中已确认；本审查未修改业务实现 |
| 测试计划/用例已生成 | 已有 LAN 计划与 31 项主机集成用例；复核追踪见 HOST-R01–R04 |
| 自动化测试已执行 | 31 项通过，另真实默认接收时限探针通过 |
| 人工验证已执行 | 未执行 |
| 剩余未验证项 | 真实跨机、防火墙增删、停止/重启、容量及真实断连观测 |
| 独立复核通过 | 本次主机脚本修复范围通过；不代表整体平台所有工作包通过 |
| CI 通过 | 本审查未执行、未核实 |
| 开发最终确认 | 待主线整合与用户最终验收 |
| 人工代码评审通过 | 未执行 |
| 允许发布 | 本审查不作发布授权；本地试点按主线交付门禁推进 |

AI 自检结论：**有条件通过**。4 项原发现已修复复验，剩余事项均按实际验证边界列出。Codex 自检通过不等于开发自测确认、人工代码评审、CI 验证或发布审批通过。
