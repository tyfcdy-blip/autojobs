#requires -Version 7.3
<# 仅停止 start_local.ps1 留存且 PID/启动时间/程序路径均匹配的本地进程。 #>
[CmdletBinding()]
param()

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$runtimeFile = Join-Path $projectRoot 'data/tmp/platform-processes.json'
if (-not (Test-Path -LiteralPath $runtimeFile)) {
    Write-Output '没有本启动器登记的进程；未停止任何程序。'
    return
}
$records = @(Get-Content -LiteralPath $runtimeFile -Raw | ConvertFrom-Json)
# 先停派发，再停执行端和 API；运行中任务被强制停止后必须核对，不能冒充成功。
foreach ($serviceName in @('control', 'agent', 'frontend', 'backend')) {
    foreach ($record in $records | Where-Object { $_.name -eq $serviceName }) {
        $process = Get-Process -Id $record.pid -ErrorAction SilentlyContinue
        if (-not $process) { continue }
        # 新版PowerShell会把JSON日期自动解析为DateTime；比较UTC ticks，避免文化格式误拒。
        if ($process.StartTime.ToUniversalTime().Ticks -ne ([datetime]$record.started_at).ToUniversalTime().Ticks -or $process.Path -ne $record.executable) {
            throw "进程身份不匹配：$serviceName。未停止此进程。"
        }
        & taskkill /PID $record.pid /T /F | Out-Null
        if ($LASTEXITCODE -ne 0 -and (Get-Process -Id $record.pid -ErrorAction SilentlyContinue)) {
            throw "无法停止 $serviceName，保留原进程记录。"
        }
    }
}
Write-Output '已停止登记的本地服务；数据库和所有数据保留。'
