# V11-01 独立复核与 GitHub 同步脚本检查

日期：2026-11-28（Asia/Shanghai）。复核者：`/root/v11_disconnect_audit`。模式：独立审查，只读源码与临时合成测试；本报告是唯一获准写入的仓库文件，未提交、部署或推送。

## V11-01 心跳韧性复核

范围：`apps/agent/src/autojobs_agent/status.py`、`cloud/reporter.py`、`cloud/connection_history.py`、`tests/test_heartbeat_resilience.py`、`tests/test_cloud_tls.py` 的本轮差异；对照 `heartbeat-report.json` 与 `heartbeat-tests.xml`。

结论：**本范围独立复核通过，无未关闭 P0/P1/P2。**

- 心跳仅取 worker 与活动账本，不读取连接旁路文件、旧运行结果或待发事件计数；旁路损坏回归通过。
- 关键证据无法解析时上报 `worker_online=false`，不改写或释放本机旧占用。服务端已有语义不会把该状态当成空闲。
- 诊断仅含时间、固定错误码、异常类型与次数，保留两份各最多 128 KiB 日志。诊断写入失败不会阻断心跳，不输出原始异常、业务参数、URL 或 Token。
- 暂时状态写入/客户端构造故障继续重试；身份撤销仍停止上报。
- TLS 用例调整为初始化后退出，仍检查三处绑定 CA；预先停止不初始化另有用例。没有降低证书或主机名校验。

首次独立执行八个模块：

```powershell
$env:PYTHONUTF8='1'
apps/agent/.venv/Scripts/python.exe -m pytest apps/agent/tests/test_heartbeat_resilience.py apps/agent/tests/test_cloud_reporter.py apps/agent/tests/test_status.py apps/agent/tests/test_cloud_client.py apps/agent/tests/test_cloud_credentials.py apps/agent/tests/test_cloud_tls.py apps/agent/tests/test_cloud_prefix.py apps/agent/tests/test_windows_snapshot.py -q
```

结果为 **114 passed、0 failed、0 skipped，27.76 秒，退出码 0**。

独立故障探针发现 P2：`worker.json` 中有限大小的超大整数时间戳触发 `OverflowError`；活动账本深度 3000 的 JSON 触发 `RecursionError`。初稿轻量快照未捕获，心跳会被中断。主线已补齐异常边界，并在关键状态保守回退测试增加 `overflow_timestamp` 和 `deep_request`。

修复后独立复验：

```powershell
$env:PYTHONUTF8='1'
apps/agent/.venv/Scripts/python.exe -m pytest apps/agent/tests/test_heartbeat_resilience.py -q -k 'deep_request or overflow_timestamp'
```

结果为 **2 passed、17 deselected，1.14 秒，退出码 0**。两项均断言真实发送心跳、`worker_online=false`、无活动声明、明确本地错误码及诊断记录。P2 已关闭；此处不把修复前 114 项与复验 2 项写成一次完整 116 项运行。

未验证边界：两台现场执行电脑实际掉线原因、线上恢复、命令线程初始化恢复、真实钉钉、生产部署、人工验收及 CI。测试仅隔离本地状态/数据库和受控网络边界。

## GitHub 同步脚本独立检查

范围：`scripts/github_sync.ps1`；要求系统代理、官方远端、TLS 验证、无额外推送和无代理配置持久改动。**初次发现的 P1 已修复并独立复验关闭，当前范围通过。**

初稿 P1：脚本只核对原始 `remote.origin.url/pushurl`，并设置通用 `http.sslVerify=true` 与 GitHub 根级代理；这不保证 Git 实际采用的推送地址、TLS 和代理设置。

以下全部为只读 Git 配置解析，使用临时命令级配置，**未访问示例站点、未 fetch/push、未写持久配置**：

```powershell
git -c url.https://example.invalid/.pushInsteadOf=https://github.com/ -c url.https://github.com/tyfcdy-blip/autojobs.git.insteadOf=https://github.com/tyfcdy-blip/autojobs.git remote get-url --push origin
git -c http.https://github.com/.sslVerify=false -c http.sslVerify=true config --get-urlmatch http.sslVerify https://github.com/tyfcdy-blip/autojobs.git
git -c http.https://github.com/tyfcdy-blip/autojobs.git.proxy=http://example.invalid:8080 -c http.proxy=http://127.0.0.1:7897 -c http.https://github.com/.proxy=http://127.0.0.1:7897 config --get-urlmatch http.proxy https://github.com/tyfcdy-blip/autojobs.git
```

实际输出分别为：`https://example.invalid/tyfcdy-blip/autojobs.git`、`false`、`http://example.invalid:8080`，均退出码 0。证明 `pushInsteadOf` 及 URL 更具体的配置仍会胜出。

主线已修订：使用相同 Git 参数检查有效 fetch/push URL 均仅有一个且等于官方地址；对精确仓库 URL 设置 TLS、代理和重定向配置；关闭 `push.followTags` 并在 push 明确使用 `--no-follow-tags --recurse-submodules=no`；去掉 `-u`，避免保存分支 upstream。

从最终 PowerShell AST 提取真实 `$gitOptions`，注入上述不利配置并运行只读 Git 解析，六项结果全部通过，退出码 0：

| 验证项 | 最终结果 |
| --- | --- |
| `insteadOf` 对 fetch 的改写 | 实际地址仍为官方仓库 |
| `pushInsteadOf` 对 push 的改写 | 实际地址仍为官方仓库 |
| URL 级关闭 TLS | 有效 `sslVerify=true` |
| 更窄仓库级旧代理 | 使用本次精确仓库级代理 |
| URL 级允许重定向 | 有效 `followRedirects=false` |
| 全局自动跟随标签 | 有效 `push.followTags=false` |

追加检查发现 Git 官方本机文档 `git-config.html:6460` 说明 `GIT_SSL_NO_VERIFY` 环境变量可覆盖 TLS 配置。主线已在任何 Git 调用之前拒绝非空该变量，不修改其值。独立探针将 `git` 函数替换为“调用即失败”，仅为本次 PowerShell 进程设置该变量为 `1`；`Invoke-ProjectGitSync 'check'` 按预期拒绝，未调用 Git，变量仍为 `1`，探针最后恢复原进程值。退出码 0，网络调用 0。

最终真实只读检查：

```powershell
./scripts/github_sync.ps1 -Action check
```

结果：使用当前系统代理 `http://127.0.0.1:7900`，官方 GitHub 返回 `main` 与 `codex/v1.0-baseline-20261128` 均为 `d8c2458b6cec7db0acf929cb0848c3a900fb58a1`，退出码 0。执行前后比较 `.git/config` 与用户 `.gitconfig` 的 SHA256 均一致。未 fetch、未 push；push 路径仅做静态参数与有效 URL 核查，没有实推验证。

## Windows abandoned mutex 测试修复复核

单独复核 `apps/agent/tests/test_windows_mutex.py::test_abandoned_mutex_is_reported_for_recovery`。生产 `apps/agent/src/autojobs_agent/windows/mutex.py` 本轮没有差异。

测试在线程内部打开真实线程句柄，原有 Python `join` 和 `not thread.is_alive()` 断言仍保留；随后以 `WaitForSingleObject(thread_handle, 5000) == WAIT_OBJECT_0` 确认 Windows 内核线程已经终止，再获取同名互斥并断言 `mutex.abandoned`。原获取成功和 abandoned 断言均未删除或放宽，没有跳过、固定成功或无限等待；线程/互斥句柄均在 finally 关闭。属于收紧前置同步，未降低产品断言。

独立执行：

```powershell
$env:PYTHONUTF8='1'
apps/agent/.venv/Scripts/python.exe -m pytest apps/agent/tests/test_windows_mutex.py::test_abandoned_mutex_is_reported_for_recovery -q
```

结果：**1 passed，0 failed，0 skipped，0.02 秒，退出码 0**。此项独立复验通过。主线报告的全量回归和 100 次循环不计作本审查者执行结果；没有并行启动 agent 大测试。

## 审查操作说明

一次早期临时探针因审查脚本自身 SQLite 连接未显式关闭，临时目录清理遇到 WinError32；不是产品测试失败。后续探针使用显式关闭连接，执行及临时清理成功。首次残留目录 `C:\WINDOWS\TEMP\autojobs-review-1qvmzqyy` 仅包含合成 SQLite 数据；精确路径清理请求被自动审批策略拒绝，未绕过，主线已指示不再尝试。

Codex 独立复核不等于开发最终确认、人工代码评审、CI 验证或发布审批通过。
