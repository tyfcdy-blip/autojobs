@echo off
setlocal
chcp 65001 >nul
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoProfile -STA -ExecutionPolicy Bypass -File "%~dp0start.ps1"
set "agent_exit=%errorlevel%"
echo.
pause
exit /b %agent_exit%
