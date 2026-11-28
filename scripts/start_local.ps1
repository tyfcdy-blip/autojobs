#requires -Version 7.3
<# 本机开发服务启动器；不创建账号、不迁移数据库、不覆盖已有进程。 #>
[CmdletBinding()]
param([switch]$SkipAgent)

$ErrorActionPreference = 'Stop'
$projectRoot = Split-Path -Parent $PSScriptRoot
$runtimeFile = Join-Path $projectRoot 'data/tmp/platform-processes.json'
$databaseFile = Join-Path $projectRoot 'data/tmp/m1a-database-config.json'
$notificationFile = Join-Path $projectRoot 'data/tmp/local-notification.key'
$backendPython = Join-Path $projectRoot 'apps/backend/.venv/Scripts/python.exe'
$agentPython = Join-Path $projectRoot 'apps/agent/.venv/Scripts/python.exe'
$agentState = Join-Path $projectRoot 'data/tmp/local-agent'

foreach ($requiredFile in @($databaseFile, $notificationFile, $backendPython)) {
    if (-not (Test-Path -LiteralPath $requiredFile -PathType Leaf)) {
        throw "缺少本地启动文件：$requiredFile。请先按本地运行手册准备。"
    }
}
foreach ($portNumber in @(8000, 5173)) {
    if (Get-NetTCPConnection -State Listen -LocalPort $portNumber -ErrorAction SilentlyContinue) {
        throw "端口 $portNumber 已有服务。本次没有接管或停止它，请先核对现有进程。"
    }
}
if (Test-Path -LiteralPath $runtimeFile) {
    $previousProcesses = Get-Content -LiteralPath $runtimeFile -Raw | ConvertFrom-Json
    foreach ($record in $previousProcesses) {
        $existingProcess = Get-Process -Id $record.pid -ErrorAction SilentlyContinue
        if ($existingProcess -and $existingProcess.StartTime.ToUniversalTime().Ticks -eq ([datetime]$record.started_at).ToUniversalTime().Ticks) {
            throw "本项目的 $($record.name) 仍在运行，未启动第二份。"
        }
    }
}
$nodeExecutable = (Get-Command node -ErrorAction Stop).Source
$databaseConfig = Get-Content -LiteralPath $databaseFile -Raw | ConvertFrom-Json
$notificationKey = (Get-Content -LiteralPath $notificationFile -Raw).Trim()
$processRecords = [System.Collections.Generic.List[object]]::new()
$environmentNames = @('AUTOJOBS_DATABASE_URL', 'AUTOJOBS_DATABASE_SCHEMA', 'AUTOJOBS_ALLOWED_ORIGINS', 'AUTOJOBS_SECURE_COOKIES', 'AUTOJOBS_NOTIFICATION_KEY', 'PYTHONUTF8', 'PYTHONIOENCODING')
$previousEnvironment = @{}
foreach ($variableName in $environmentNames) {
    $previousEnvironment[$variableName] = [Environment]::GetEnvironmentVariable($variableName, 'Process')
}

function Start-ProjectProcess {
    param([string]$Name, [string]$Executable, [string[]]$Arguments, [string]$Directory)
    $launched = Start-Process -FilePath $Executable -ArgumentList $Arguments -WorkingDirectory $Directory -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $projectRoot "logs/local-$Name.out.log") -RedirectStandardError (Join-Path $projectRoot "logs/local-$Name.err.log")
    $processRecords.Add(@{name=$Name;pid=$launched.Id;started_at=$launched.StartTime.ToUniversalTime().ToString('o');executable=$Executable})
    ConvertTo-Json -InputObject @($processRecords.ToArray()) | Set-Content -LiteralPath $runtimeFile -Encoding utf8
    return $launched
}

try {
    & docker compose --env-file (Join-Path $projectRoot 'config/deploy/.env') -f (Join-Path $projectRoot 'config/deploy/compose.dev.yml') up -d --wait postgres
    if ($LASTEXITCODE -ne 0) { throw '本地PostgreSQL未就绪；请检查Docker Desktop。' }
    $env:PYTHONUTF8 = '1'
    $env:PYTHONIOENCODING = 'utf-8'
    $env:AUTOJOBS_DATABASE_URL = $databaseConfig.url
    $env:AUTOJOBS_DATABASE_SCHEMA = 'public'
    $env:AUTOJOBS_ALLOWED_ORIGINS = '["http://127.0.0.1:5173","http://localhost:5173"]'
    $env:AUTOJOBS_SECURE_COOKIES = 'false'
    $env:AUTOJOBS_NOTIFICATION_KEY = $notificationKey
    # 进程存活不代表数据库可用；先核对连接和已安装的迁移版本。
    @'
from sqlalchemy import text
from alembic.script import ScriptDirectory
from autojobs.settings import Settings
from autojobs.migration import migration_config
from autojobs.persistence.database import Database
import sys
settings = Settings()
database = Database(settings)
try:
    with database.engine.connect() as connection:
        revision = connection.execute(text("SELECT version_num FROM alembic_version")).scalar_one()
        expected = ScriptDirectory.from_config(migration_config(settings)).get_current_head()
        if revision != expected:
            raise RuntimeError("migration_required")
        connection.execute(text("SELECT id FROM users LIMIT 1"))
except Exception:
    print("本地数据库未就绪或尚未升级；未启动服务。", file=sys.stderr)
    raise SystemExit(1) from None
finally:
    database.close()
'@ | & $backendPython -
    if ($LASTEXITCODE -ne 0) { throw '请检查本地数据库和迁移状态。' }
    $backend = Start-ProjectProcess 'backend' $backendPython @('-m', 'autojobs.cli', 'serve', '--host', '127.0.0.1', '--port', '8000') $projectRoot
    $control = Start-ProjectProcess 'control' $backendPython @('-m', 'autojobs.cli', 'control') $projectRoot
    # 浏览器与执行端不需要继承数据库或机器人加密密钥。
    Remove-Item Env:AUTOJOBS_DATABASE_URL, Env:AUTOJOBS_NOTIFICATION_KEY
    $frontend = Start-ProjectProcess 'frontend' $nodeExecutable @('node_modules/vite/bin/vite.js', '--host', '127.0.0.1', '--port', '5173', '--strictPort') (Join-Path $projectRoot 'apps/frontend')
    if (-not $SkipAgent -and (Test-Path -LiteralPath (Join-Path $agentState 'registration.dpapi'))) {
        $agent = Start-ProjectProcess 'agent' $agentPython @('-m', 'autojobs_agent.cli', '--state-dir', ('"' + $agentState + '"'), 'serve') $projectRoot
    }
    $readyDeadline = (Get-Date).AddSeconds(25)
    $servicesReady = $false
    do {
        try {
            $apiResponse = Invoke-WebRequest 'http://127.0.0.1:8000/api/auth/session' -SkipHttpErrorCheck -TimeoutSec 2
            $webResponse = Invoke-WebRequest 'http://127.0.0.1:5173/' -SkipHttpErrorCheck -TimeoutSec 2
            if ($apiResponse.StatusCode -eq 401 -and $webResponse.StatusCode -eq 200) { $servicesReady = $true; break }
        } catch [System.Net.Http.HttpRequestException] {
            # 启动期间连接尚未建立，在有界窗口内继续等待。
        } catch [System.Threading.Tasks.TaskCanceledException] {
            # 单次请求有超时，总等待窗口同样有界。
        }
        Start-Sleep -Milliseconds 300
    } while ((Get-Date) -lt $readyDeadline)
    if (-not $servicesReady) { throw '网页或API未在25秒内就绪；已启动进程记录保留，请查看logs目录。' }
    foreach ($record in $processRecords) {
        if (-not (Get-Process -Id $record.pid -ErrorAction SilentlyContinue)) {
            throw "$($record.name) 启动后退出，请查看 logs/local-$($record.name).err.log。已启动进程保留在记录中。"
        }
    }
    Write-Output '本地后台服务已启动：http://127.0.0.1:5173。账号见 data/tmp/local-access.json。'
} finally {
    foreach ($variableName in $environmentNames) {
        [Environment]::SetEnvironmentVariable($variableName, $previousEnvironment[$variableName], 'Process')
    }
}
