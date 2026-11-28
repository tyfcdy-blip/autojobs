$ErrorActionPreference = 'Stop'
Set-StrictMode -Version 2.0
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
$OutputEncoding = [Console]::OutputEncoding
$BundleRoot = $PSScriptRoot
$StateDirectory = Join-Path $BundleRoot 'state'
$AgentPython = Join-Path $BundleRoot '.venv\Scripts\python.exe'
$ProcessRecord = Join-Path $BundleRoot 'worker-process.json'

function Enter-LauncherLock {
    try {
        return [System.IO.File]::Open((Join-Path $BundleRoot '.launcher.lock'), 'OpenOrCreate', 'ReadWrite', 'None')
    } catch {
        throw '另一个启动或停止窗口正在操作此执行端，请等待其完成。'
    }
}

function Read-BundleConfig {
    $config = Get-Content -LiteralPath (Join-Path $BundleRoot 'bundle-config.json') -Raw -Encoding UTF8 | ConvertFrom-Json
    $raw = [string]$config.server_url
    # 必须先检查原始路径，防止 Uri 自动消除点段或编码后进入其他应用。
    if ($raw.Length -gt 2048 -or $raw -match '[\x00-\x20\x7f\\%?#]' -or
        $raw -cnotmatch '^https://[^/@]+((?:/[A-Za-z0-9_-]+)*/?)$') {
        throw '执行端地址格式无效，请重新获取完整安装包。'
    }
    try { $origin = [Uri]$raw } catch { throw '执行端地址格式无效，请重新获取完整安装包。' }
    if ($config.format_version -ne 1 -or -not $origin.IsAbsoluteUri -or $origin.Scheme -ne 'https' -or
        $origin.UserInfo -or $origin.Port -lt 1 -or $origin.Query -or $origin.Fragment) {
        throw '执行端配置无效，请重新获取完整安装包。'
    }
    $caMode = if ($config.PSObject.Properties['ca_mode']) { [string]$config.ca_mode } else { 'custom' }
    if ($caMode -cnotin @('custom', 'default')) { throw '执行端证书模式无效。' }
    return $config
}

function Get-BundleCaFile($Config) {
    # 旧LAN包缺少ca_mode，继续要求原公共CA；新云端包明确使用默认信任。
    $mode = if ($Config.PSObject.Properties['ca_mode']) { [string]$Config.ca_mode } else { 'custom' }
    $path = Join-Path $BundleRoot 'root-ca.pem'
    if ($mode -ceq 'default') {
        if (Test-Path -LiteralPath $path) { throw '云端包目录残留了自定义CA，请在新目录解压原始完整安装包。' }
        return $null
    }
    if ($mode -cne 'custom' -or -not (Test-Path -LiteralPath $path -PathType Leaf)) {
        throw '执行端公共CA缺失或证书模式无效，请重新获取完整安装包。'
    }
    return $path
}

function Get-Sha256([string]$Path) {
    $stream = [System.IO.File]::OpenRead($Path)
    $hasher = [System.Security.Cryptography.SHA256]::Create()
    try { return [BitConverter]::ToString($hasher.ComputeHash($stream)).Replace('-', '') }
    finally { $hasher.Dispose(); $stream.Dispose() }
}

function Test-BundleIntegrity {
    $manifest = Join-Path $BundleRoot 'SHA256SUMS.txt'
    foreach ($line in Get-Content -LiteralPath $manifest -Encoding UTF8) {
        if ($line -notmatch '^([a-f0-9]{64})  ([A-Za-z0-9_./+\-\u4e00-\u9fff]+)$') {
            throw '安装包校验清单格式错误。'
        }
        $expected = $Matches[1]
        $relative = $Matches[2]
        $target = [System.IO.Path]::GetFullPath((Join-Path $BundleRoot $relative))
        if (-not $target.StartsWith($BundleRoot.TrimEnd('\') + '\', [StringComparison]::OrdinalIgnoreCase)) {
            throw '安装包校验清单包含目录外路径。'
        }
        if (-not (Test-Path -LiteralPath $target -PathType Leaf) -or
            (Get-Sha256 $target) -ne $expected) {
            throw "安装包文件缺失或校验失败：$relative。请重新解压完整安装包。"
        }
    }
}

function Get-PythonDetails([string]$Executable, [string[]]$Prefix = @()) {
    $probe = 'import json,sys,struct; print(json.dumps({''executable'':sys.executable,''version'':list(sys.version_info[:2]),''platform'':sys.platform,''bits'':struct.calcsize(''P'')*8}))'
    try {
        $details = (& $Executable @Prefix -c $probe 2>$null | Out-String) | ConvertFrom-Json
        if ($LASTEXITCODE -eq 0 -and $details.version[0] -eq 3 -and $details.version[1] -eq 12 -and
            $details.platform -eq 'win32' -and $details.bits -eq 64) { return $details }
    } catch { return $null }
    return $null
}

function Find-Python312 {
    $launcher = Get-Command py.exe -ErrorAction SilentlyContinue
    if ($launcher) {
        $details = Get-PythonDetails -Executable $launcher.Source -Prefix @('-3.12')
        if ($details) { return $details.executable }
    }
    $python = Get-Command python.exe -ErrorAction SilentlyContinue
    if ($python -and $python.Source -notlike '*\Microsoft\WindowsApps\*') {
        $details = Get-PythonDetails -Executable $python.Source
        if ($details) { return $details.executable }
    }
    throw '没有找到 64 位 Python 3.12。请先安装并勾选 Add python.exe to PATH，再重新双击。'
}

function Get-OwnedWorker {
    if (-not (Test-Path -LiteralPath $ProcessRecord)) { return $null }
    $record = Get-Content -LiteralPath $ProcessRecord -Raw -Encoding UTF8 | ConvertFrom-Json
    $process = Get-Process -Id ([int]$record.pid) -ErrorAction SilentlyContinue
    if (-not $process) { return $null }
    if ($process.StartTime.ToUniversalTime().Ticks.ToString() -ne [string]$record.started_utc_ticks -or
        $process.Path -ne [string]$record.executable -or
        $process.Path -ne $AgentPython) {
        throw '进程记录与当前进程不匹配；为避免操作其他程序，已停止。请保留文件并联系维护人员。'
    }
    return $process
}

function Read-AgentStatus {
    $contents = & $AgentPython -m autojobs_agent.cli --state-dir $StateDirectory status
    if ($LASTEXITCODE -ne 0) { throw '无法读取执行端状态。请保留 state 和 logs 目录并联系维护人员。' }
    return ($contents | Out-String | ConvertFrom-Json)
}

function Show-AgentStatus($Status) {
    Write-Host ('执行端进程在线：' + $Status.worker.online)
    Write-Host ('中台连接状态：' + $Status.cloud.status)
    if ($Status.cloud.error_code) { Write-Host ('连接错误：' + $Status.cloud.error_code) -ForegroundColor Yellow }
    if ($Status.active_run) { Write-Host ('正在执行：' + $Status.active_run.run_id + ' / ' + $Status.active_run.state) }
    if ($Status.execution) { Write-Host ('任务通道已连接：' + $Status.execution.connected) }
    Write-Host ('任务配置请填写此 Python 路径：' + $AgentPython)
    Write-Host ('日志目录：' + (Join-Path $BundleRoot 'logs'))
}

function Wait-CloudConnection($Process) {
    $deadline = [DateTime]::UtcNow.AddSeconds(30)
    do {
        $Process.Refresh()
        if ($Process.HasExited) { throw '后台执行端已退出，请查看 logs\worker.stderr.log。可能本机已有另一个执行端运行。' }
        $status = Read-AgentStatus
        if ($status.worker.online -and $status.cloud.status -eq 'connected') {
            Write-Host '执行端已启动，并已成功连接中台。关闭本窗口后仍会运行。' -ForegroundColor Green
            Show-AgentStatus $status
            return
        }
        Start-Sleep -Seconds 1
    } while ([DateTime]::UtcNow -lt $deadline)
    Show-AgentStatus $status
    throw '执行端进程已运行，但 30 秒内未确认连上中台。请检查中台服务、两台电脑的网络和中台防火墙端口；稍后双击“查看状态.cmd”。不要反复重新配对。'
}
