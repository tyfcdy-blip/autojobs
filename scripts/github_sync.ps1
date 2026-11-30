param(
    [ValidateSet('check', 'fetch', 'push')]
    [string]$Action = 'check'
)

$ErrorActionPreference = 'Stop'

function ConvertTo-GitProxy([bool]$Enabled, [string]$Server, [string]$PacUrl) {
    if (-not $Enabled) {
        if ($PacUrl) { throw '当前使用自动代理脚本，Git不能直接解析。请在代理软件开启固定的系统代理后再试。' }
        return ''
    }
    $entries = @{}
    foreach ($part in $Server.Split(';')) {
        $pair = $part.Trim().Split('=', 2)
        if ($pair.Count -eq 2) { $entries[$pair[0].ToLowerInvariant()] = $pair[1] }
        elseif ($pair[0]) { $entries['default'] = $pair[0] }
    }
    $candidate = $entries['https']
    if (-not $candidate) { $candidate = $entries['http'] }
    if (-not $candidate) { $candidate = $entries['default'] }
    if (-not $candidate) { throw '系统代理没有可用的HTTP/HTTPS地址。' }
    if ($candidate -notmatch '^[a-zA-Z]+://') { $candidate = 'http://' + $candidate }
    $proxyUri = $null
    if (-not [Uri]::TryCreate($candidate, [UriKind]::Absolute, [ref]$proxyUri) -or
        $proxyUri.Scheme -notin @('http', 'https') -or -not $proxyUri.Host -or
        $proxyUri.UserInfo -or $proxyUri.Query -or $proxyUri.Fragment -or $proxyUri.AbsolutePath -ne '/') {
        throw '系统代理地址格式不受支持；请在代理软件配置无内嵌凭据的HTTP系统代理。'
    }
    return $proxyUri.GetLeftPart([UriPartial]::Authority)
}

function Invoke-ProjectGitSync([string]$Operation) {
    if ($env:GIT_SSL_NO_VERIFY) { throw '当前环境变量关闭了Git证书验证。请清除GIT_SSL_NO_VERIFY后重试，未执行网络操作。' }
    $repository = Split-Path -Parent $PSScriptRoot
    $expected = 'https://github.com/tyfcdy-blip/autojobs.git'
    $remote = & git -C $repository config --get remote.origin.url
    if ($LASTEXITCODE -ne 0 -or $remote -ne $expected) { throw 'origin不是本项目已确认的GitHub仓库，未执行网络操作。' }
    $pushUrl = & git -C $repository config --get remote.origin.pushurl
    if ($pushUrl -and $pushUrl -ne $expected) { throw '存在不同的pushurl，未执行网络操作。' }
    $settings = Get-ItemProperty -LiteralPath 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Internet Settings'
    $proxy = ConvertTo-GitProxy ([bool]$settings.ProxyEnable) $settings.ProxyServer $settings.AutoConfigURL
    # 命令级参数覆盖旧端口与全局URL改写，不改系统/Git配置，不把登录凭据交给中转站。
    $gitOptions = @('-C', $repository, '-c', "http.proxy=$proxy", '-c', "http.https://github.com/.proxy=$proxy",
        '-c', "http.$expected.proxy=$proxy", '-c', "url.$expected.insteadOf=$expected",
        '-c', "url.$expected.pushInsteadOf=$expected", '-c', 'http.sslVerify=true',
        '-c', "http.$expected.sslVerify=true", '-c', 'http.followRedirects=false',
        '-c', "http.$expected.followRedirects=false", '-c', 'push.followTags=false')
    # 验证实际生效地址；全局 pushInsteadOf、多个远端或更窄规则不能悄悄改变目标。
    $fetchTargets = @(& git @gitOptions remote get-url --all origin)
    if ($LASTEXITCODE -ne 0 -or $fetchTargets.Count -ne 1 -or $fetchTargets[0] -ne $expected) {
        throw 'Git的实际读取地址被其他配置改写，未执行网络操作。'
    }
    $pushTargets = @(& git @gitOptions remote get-url --push --all origin)
    if ($LASTEXITCODE -ne 0 -or $pushTargets.Count -ne 1 -or $pushTargets[0] -ne $expected) {
        throw 'Git的实际推送地址被其他配置改写，未执行网络操作。'
    }
    if ($proxy) { Write-Host ('本次使用当前系统代理：' + $proxy) }
    else { Write-Host '当前未开启系统代理，本次直接连接GitHub。' }
    if ($Operation -eq 'check') { & git @gitOptions ls-remote --heads origin }
    elseif ($Operation -eq 'fetch') { & git @gitOptions fetch origin }
    else {
        $branch = & git -C $repository symbolic-ref --quiet --short HEAD
        if ($LASTEXITCODE -ne 0 -or -not $branch) { throw '当前不是普通分支，未推送。' }
        Write-Host ('推送当前分支：' + $branch)
        & git @gitOptions push --no-follow-tags --recurse-submodules=no origin "HEAD:refs/heads/$branch"
    }
    if ($LASTEXITCODE -ne 0) { throw 'Git同步未完成，请根据上方网络或认证提示处理。没有改动代理配置。' }
}

if ($MyInvocation.InvocationName -ne '.') { Invoke-ProjectGitSync $Action }
