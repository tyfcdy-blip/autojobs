#requires -Version 7.3
<# 复用本机 API，只启动局域网 HTTPS 设备入口；不迁移、不启动第二个调度器。 #>
[CmdletBinding()]
param([string]$HostAddress, [int]$Port = 8443)
$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$hostDirectory = Join-Path $projectRoot 'data/tmp/lan-host'
$runtimeFile = Join-Path $hostDirectory 'process.json'
$python = Join-Path $projectRoot 'apps/backend/.venv/Scripts/python.exe'
$entry = Join-Path $PSScriptRoot 'lan_host.py'
if (-not $HostAddress) {
    if (Test-Path -LiteralPath (Join-Path $hostDirectory 'host-config.json')) {
        $HostAddress = (Get-Content -Raw -LiteralPath (Join-Path $hostDirectory 'host-config.json') | ConvertFrom-Json).host
    } else {
        $routes = @(Get-NetRoute -AddressFamily IPv4 -DestinationPrefix '0.0.0.0/0' | Sort-Object RouteMetric)
        if ($routes.Count -eq 0) { throw '未找到可用的局域网连接。' }
        $HostAddress = (Get-NetIPAddress -AddressFamily IPv4 -InterfaceIndex $routes[0].InterfaceIndex | Where-Object { $_.AddressState -eq 'Preferred' -and $_.IPAddress -notlike '169.254.*' } | Select-Object -First 1).IPAddress
    }
}
if (-not (Get-NetIPAddress -AddressFamily IPv4 -IPAddress $HostAddress -ErrorAction SilentlyContinue)) { throw '配置的局域网地址不属于本机；请核对地址后重新生成接入包。' }
if (Test-Path -LiteralPath $runtimeFile) {
    $record = Get-Content -LiteralPath $runtimeFile -Raw | ConvertFrom-Json
    $existing = Get-Process -Id $record.pid -ErrorAction SilentlyContinue
    if ($existing -and $existing.StartTime.ToUniversalTime().Ticks -eq ([datetime]$record.started_at).ToUniversalTime().Ticks -and $existing.Path -eq $record.executable) {
        & $python $entry --directory $hostDirectory probe
        if ($LASTEXITCODE -ne 0) { throw '现有接入进程尚未就绪，请检查 logs/lan-host.err.log。' }
        Write-Output '局域网入口已在运行。'
        return
    }
}
if (Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue) { throw '接入端口已有其他程序占用，未停止任何程序。' }
$apiResponse = Invoke-WebRequest 'http://127.0.0.1:8000/api/auth/session' -SkipHttpErrorCheck -TimeoutSec 3
if ($apiResponse.StatusCode -ne 401) { throw '请先启动本机中台 API。' }
New-Item -ItemType Directory -Path $hostDirectory -Force | Out-Null
# 私钥目录禁用继承，只授予当前用户。先限制 ACL，再生成密钥。
$ownerSid = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
& icacls.exe $hostDirectory /inheritance:r /grant:r "*${ownerSid}:(OI)(CI)F" | Out-Null
if ($LASTEXITCODE -ne 0) { throw '无法保护证书目录，未生成私钥。' }
& $python $entry --directory $hostDirectory prepare --host $HostAddress --port $Port
if ($LASTEXITCODE -ne 0) { throw '接入证书准备失败。' }
New-Item -ItemType Directory -Path (Join-Path $projectRoot 'logs') -Force | Out-Null
$launched = Start-Process -FilePath $python -ArgumentList @(('"' + $entry + '"'), '--directory', ('"' + $hostDirectory + '"'), 'serve') -WorkingDirectory $projectRoot -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $projectRoot 'logs/lan-host.out.log') -RedirectStandardError (Join-Path $projectRoot 'logs/lan-host.err.log')
@{pid=$launched.Id;started_at=$launched.StartTime.ToUniversalTime().ToString('o');executable=$python} | ConvertTo-Json | Set-Content -LiteralPath $runtimeFile -Encoding utf8
$deadline = (Get-Date).AddSeconds(20)
do {
    Start-Sleep -Milliseconds 400
    if (-not (Get-Process -Id $launched.Id -ErrorAction SilentlyContinue)) { throw '接入入口启动后退出，请查看 logs/lan-host.err.log。' }
    & $python $entry --directory $hostDirectory probe 2>$null
    if ($LASTEXITCODE -eq 0) {
        Write-Output "局域网设备入口已启动：https://${HostAddress}:${Port}。管理页面仍在 http://127.0.0.1:5173。"
        return
    }
} while ((Get-Date) -lt $deadline)
throw '20 秒内未就绪；进程记录保留，请检查日志。'
