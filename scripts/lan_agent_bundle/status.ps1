. (Join-Path $PSScriptRoot 'common.ps1')
try {
    if (-not (Test-Path -LiteralPath $AgentPython -PathType Leaf)) { throw '尚未安装，请先双击“启动执行端.cmd”。' }
    Show-AgentStatus (Read-AgentStatus)
    exit 0
} catch {
    Write-Host ('无法查看状态：' + $_.Exception.Message) -ForegroundColor Red
    exit 1
}
