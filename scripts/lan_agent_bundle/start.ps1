. (Join-Path $PSScriptRoot 'common.ps1')
$launcherLock = $null
try {
    $launcherLock = Enter-LauncherLock
    Set-Location -LiteralPath $BundleRoot
    $config = Read-BundleConfig
    Test-BundleIntegrity
    $caFile = Get-BundleCaFile $config
    $worker = Get-OwnedWorker
    if ($worker) {
        Write-Host '检测到此执行端已经启动，正在核实中台连接。'
        Wait-CloudConnection $worker
        exit 0
    }
    $basePython = Find-Python312
    Write-Host ('已找到 Python 3.12：' + $basePython)
    $createdEnvironment = $false
    if (-not (Test-Path -LiteralPath $AgentPython -PathType Leaf)) {
        Write-Host '正在创建本安装包独立的运行环境……'
        & $basePython -m venv (Join-Path $BundleRoot '.venv')
        if ($LASTEXITCODE -ne 0) { throw '创建运行环境失败，请检查 Python 安装完整性、目录写入权限与磁盘空间。' }
        $createdEnvironment = $true
    }
    if (-not (Get-PythonDetails -Executable $AgentPython)) {
        throw '此目录内的运行环境不是 Windows 64 位 Python 3.12；请在新目录重新解压，不要移动已安装的 .venv。'
    }
    $requirements = Join-Path $BundleRoot 'requirements-offline.txt'
    $requirementsHash = Get-Sha256 $requirements
    $installMarker = Join-Path $BundleRoot '.installed.json'
    $installed = $false
    if (-not $createdEnvironment -and (Test-Path -LiteralPath $installMarker)) {
        try {
            $marker = Get-Content -LiteralPath $installMarker -Raw -Encoding UTF8 | ConvertFrom-Json
            $installed = $marker.requirements_sha256 -eq $requirementsHash -and $marker.python -eq $AgentPython
        } catch {
            Write-Host '上次安装标记不完整，将重新核实并安装随包依赖。'
        }
    }
    if (-not $installed) {
        Write-Host '正在从随包文件安装依赖（不会联网下载）……'
        & $AgentPython -m pip --isolated install --disable-pip-version-check --no-index --require-hashes --only-binary=:all: -r $requirements
        if ($LASTEXITCODE -ne 0) { throw '离线依赖安装失败。请保留错误信息并重新获取完整安装包；尚未写入安装成功标记。' }
        & $AgentPython -m pip --isolated check
        if ($LASTEXITCODE -ne 0) { throw '依赖完整性检查失败；尚未写入安装成功标记。' }
        @{ requirements_sha256 = $requirementsHash; python = $AgentPython } | ConvertTo-Json |
            Set-Content -LiteralPath $installMarker -Encoding UTF8
    }
    $status = Read-AgentStatus
    if ($status.worker.online) { throw '此状态目录已有执行进程，但不属于本启动器；请勿重复启动。' }
    if ($status.cloud.status -eq 'unpaired') {
        if ([Console]::IsInputRedirected) {
            throw '首次配对需要交互窗口，请双击“启动执行端.cmd”后输入一次性配对码；不接受管道输入。'
        }
        Write-Host ('中台地址：' + $config.server_url)
        Write-Host '请在弹出的配对窗口粘贴一次性配对码，窗口会显示已输入位数。'
        . (Join-Path $BundleRoot 'pairing_dialog.ps1')
        $pairingCode = Show-PairingDialog $config.server_url
        if (-not $pairingCode) { throw '已取消配对，执行端尚未启动。原有文件均已保留。' }
        try { Invoke-BundlePairing $pairingCode $config.server_url $caFile }
        finally { $pairingCode = $null }
    } elseif ($status.cloud.status -eq 'error' -or $status.cloud.status -eq 'revoked') {
        throw '现有设备身份异常或已被撤销。原有配对记录已保留；请联系维护人员，不要删除 state 目录尝试绕过。'
    } elseif ($status.cloud.server_url -and $status.cloud.server_url -ne $config.server_url) {
        throw '已有配对的中台地址与安装包不一致；原记录已保留，请使用原安装包或联系维护人员。'
    }
    $logDirectory = Join-Path $BundleRoot 'logs'
    [void](New-Item -ItemType Directory -Force -Path $logDirectory)
    # Start-Process 默认建立独立控制台；隐藏窗口不共享用户终端，停止时才能定向发 Ctrl+C。
    $arguments = '-m autojobs_agent.cli --state-dir "' + $StateDirectory + '" serve'
    $worker = Start-Process -FilePath $AgentPython -ArgumentList $arguments -WorkingDirectory $BundleRoot -WindowStyle Hidden -PassThru `
        -RedirectStandardOutput (Join-Path $logDirectory 'worker.stdout.log') -RedirectStandardError (Join-Path $logDirectory 'worker.stderr.log')
    @{ pid = $worker.Id; started_utc_ticks = $worker.StartTime.ToUniversalTime().Ticks.ToString(); executable = $worker.Path } |
        ConvertTo-Json | Set-Content -LiteralPath $ProcessRecord -Encoding UTF8
    Wait-CloudConnection $worker
    exit 0
} catch {
    Write-Host ('操作未完成：' + $_.Exception.Message) -ForegroundColor Red
    exit 1
} finally {
    if ($launcherLock) { $launcherLock.Dispose() }
}
