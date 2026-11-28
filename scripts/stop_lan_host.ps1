#requires -Version 7.3
<# 只停止本项目登记且身份一致的接入进程；不影响本机管理 API 和数据库。 #>
[CmdletBinding()]
param()
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$runtimeFile = Join-Path $projectRoot 'data/tmp/lan-host/process.json'
if (-not (Test-Path -LiteralPath $runtimeFile)) { Write-Output '没有登记的局域网入口。'; return }
$record = Get-Content -LiteralPath $runtimeFile -Raw | ConvertFrom-Json
$process = Get-Process -Id $record.pid -ErrorAction SilentlyContinue
if (-not $process) { Write-Output '局域网入口已停止。'; return }
if ($process.StartTime.ToUniversalTime().Ticks -ne ([datetime]$record.started_at).ToUniversalTime().Ticks -or $process.Path -ne $record.executable) { throw '进程身份不符，未停止任何程序。' }
& taskkill.exe /PID $process.Id /T /F | Out-Null
if ($LASTEXITCODE -ne 0 -and (Get-Process -Id $process.Id -ErrorAction SilentlyContinue)) { throw '接入进程未退出，保留记录供诊断。' }
Write-Output '局域网入口已停止。执行电脑会报告失联；账本、证书和本机中台保留。'
