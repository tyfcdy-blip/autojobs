#requires -Version 5.1
<# 仅在中台主机上由管理员手动运行，规则精确限制本机端口和所在子网。 #>
[CmdletBinding()]
param([Parameter(Mandatory=$true)][string]$Config, [switch]$Remove)
$ErrorActionPreference = 'Stop'
$identity = [Security.Principal.WindowsIdentity]::GetCurrent()
$principal = New-Object Security.Principal.WindowsPrincipal($identity)
if (-not $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)) { throw '请在中台主机右键此快捷文件，选择“以管理员身份运行”。' }
$settings = Get-Content -LiteralPath $Config -Raw -Encoding UTF8 | ConvertFrom-Json
$address = [System.Net.IPAddress]::Parse($settings.host)
if ($address.AddressFamily -ne [System.Net.Sockets.AddressFamily]::InterNetwork -or [System.Net.IPAddress]::IsLoopback($address)) { throw '必须指定局域网 IPv4 地址。' }
if ($settings.port -lt 1024 -or $settings.port -gt 65535) { throw '接入端口超出允许范围。' }
$ruleName = 'AutoJobs-LAN-' + $settings.port + '-' + $address.ToString().Replace('.', '_')
$existing = Get-NetFirewallRule -Name $ruleName -ErrorAction SilentlyContinue
if ($Remove) {
    if ($existing) { Remove-NetFirewallRule -Name $ruleName -ErrorAction Stop }
    Write-Output '已移除此试点命名的规则，其他防火墙规则未更改。'
    return
}
$localIp = Get-NetIPAddress -IPAddress $address.ToString() -AddressFamily IPv4 -ErrorAction Stop
if (-not (Test-Path -LiteralPath $settings.program -PathType Leaf)) { throw '中台程序不存在；请只在中台主机上运行。' }
# 由本机实际前缀计算子网，不接受配置文件注入任意远端地址范围。
$octets = $address.GetAddressBytes()
$network = @()
for ($index = 0; $index -lt 4; $index++) {
    $bits = [Math]::Max(0, [Math]::Min(8, $localIp.PrefixLength - 8 * $index))
    $mask = if ($bits -eq 0) { 0 } else { (256 - [Math]::Pow(2, 8 - $bits)) }
    $network += ([int]$octets[$index] -band [int]$mask)
}
if ($localIp.PrefixLength -lt 16) { throw '网络范围过大，未自动开放；请由管理员指定更窄的试点网段。' }
$remoteSubnet = ($network -join '.') + '/' + $localIp.PrefixLength
if ($existing) { throw '此命名规则已存在；如需更改，请先运行关闭入口，再重新开放。' }
New-NetFirewallRule -Name $ruleName -DisplayName $ruleName -Direction Inbound -Action Allow -Protocol TCP -LocalPort $settings.port -LocalAddress $address.ToString() -RemoteAddress $remoteSubnet -Program $settings.program -InterfaceAlias $localIp.InterfaceAlias -Profile Any | Out-Null
Write-Output ("已开放 AutoJobs HTTPS 端口，仅允许 " + $remoteSubnet + ' 访问。')
