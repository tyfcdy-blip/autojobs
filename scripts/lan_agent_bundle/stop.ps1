. (Join-Path $PSScriptRoot 'common.ps1')
$launcherLock = $null
try {
    $launcherLock = Enter-LauncherLock
    $worker = Get-OwnedWorker
    if (-not $worker) { Write-Host '此安装包的执行端已经停止。'; exit 0 }
    $status = Read-AgentStatus
    if ($status.active_run -or @($status.runs | Where-Object { $_.state -eq 'queued' }).Count -gt 0) {
        throw '还有运行中或排队任务。请先在中台暂停后续定时，停止运行并取消排队，再使用本按钮。'
    }
    if (-not $status.worker.online) {
        throw '当前执行状态与进程身份无法相互确认。请保留日志并联系维护人员，未强制结束任何进程。'
    }
    Write-Host '正在请求执行端正常退出……'
    # 停止助手再次用 Windows 句柄校验身份，只向该独立控制台发 SIGINT；不按进程名批量终止。
    & $AgentPython (Join-Path $BundleRoot 'stop_worker.py') --pid $worker.Id --started-utc-ticks $worker.StartTime.ToUniversalTime().Ticks.ToString() --executable $AgentPython --worker-pid $status.worker.pid --state-dir $StateDirectory
    if ($LASTEXITCODE -ne 0) { throw '无法向此执行端发送正常退出请求；未强制结束进程。请联系维护人员。' }
    if (-not $worker.WaitForExit(30000)) { throw '执行端尚未退出，可能正在清理刚收到的任务。请稍后查看状态；未强制结束进程。' }
    Write-Host '执行端已停止。设备配对、任务记录和日志均已保留。' -ForegroundColor Green
    exit 0
} catch {
    Write-Host ('停止未完成：' + $_.Exception.Message) -ForegroundColor Red
    exit 1
} finally {
    if ($launcherLock) { $launcherLock.Dispose() }
}
