#requires -Version 5.1
function New-PairingDialog([string]$ServerUrl) {
    Add-Type -AssemblyName System.Windows.Forms
    Add-Type -AssemblyName System.Drawing
    $form = New-Object System.Windows.Forms.Form
    $form.Text = '连接 AutoJobs 中台'
    $form.ClientSize = New-Object System.Drawing.Size(520, 300)
    $form.StartPosition = 'CenterScreen'
    $form.FormBorderStyle = 'FixedDialog'
    $form.MaximizeBox = $false
    $form.MinimizeBox = $false
    $form.Font = New-Object System.Drawing.Font('Microsoft YaHei UI', 10)
    $form.AutoScaleMode = 'Dpi'
    $address = New-Object System.Windows.Forms.Label
    $address.Text = '中台：' + $ServerUrl
    $address.SetBounds(24, 20, 472, 32)
    $label = New-Object System.Windows.Forms.Label
    $label.Text = '请粘贴中台生成的一次性配对码（支持 Ctrl+V）'
    $label.SetBounds(24, 62, 472, 30)
    $codeBox = New-Object System.Windows.Forms.TextBox
    $codeBox.AccessibleName = '一次性配对码'
    $codeBox.UseSystemPasswordChar = $true
    $codeBox.MaxLength = 128
    $codeBox.SetBounds(24, 98, 472, 32)
    $hint = New-Object System.Windows.Forms.Label
    $hint.AccessibleName = '配对码输入状态'
    $hint.Text = '已输入 0 / 43 位，请粘贴完整配对码。'
    $hint.SetBounds(24, 140, 472, 50)
    $showCode = New-Object System.Windows.Forms.CheckBox
    $showCode.Text = '显示配对码'
    $showCode.SetBounds(24, 194, 160, 28)
    $showCode.Add_CheckedChanged({ $codeBox.UseSystemPasswordChar = -not $showCode.Checked }.GetNewClosure())
    $submit = New-Object System.Windows.Forms.Button
    $submit.Text = '连接中台'
    $submit.Enabled = $false
    $submit.DialogResult = [System.Windows.Forms.DialogResult]::OK
    $submit.SetBounds(364, 244, 132, 36)
    $cancel = New-Object System.Windows.Forms.Button
    $cancel.Text = '取消'
    $cancel.DialogResult = [System.Windows.Forms.DialogResult]::Cancel
    $cancel.SetBounds(244, 244, 104, 36)
    $codeBox.Add_TextChanged({
        $candidate = $codeBox.Text.Trim()
        $valid = $candidate -cmatch '\A[A-Za-z0-9_-]{43}\z'
        $submit.Enabled = $valid
        if ($valid) {
            $hint.Text = '已输入 43 / 43 位，格式正确，可以连接。'
            $hint.ForeColor = [System.Drawing.Color]::DarkGreen
        } else {
            $hint.Text = '已输入 ' + $candidate.Length + ' / 43 位。仅限英文字母、数字、- 和 _。'
            $hint.ForeColor = [System.Drawing.Color]::DarkRed
        }
    }.GetNewClosure())
    $form.Controls.AddRange(@($address, $label, $codeBox, $hint, $showCode, $submit, $cancel))
    $form.AcceptButton = $submit
    $form.CancelButton = $cancel
    $form.Add_Shown({ [void]$codeBox.Focus() }.GetNewClosure())
    return [pscustomobject]@{Form=$form;CodeBox=$codeBox;Hint=$hint;ShowCode=$showCode;Submit=$submit;Cancel=$cancel}
}

function Show-PairingDialog([string]$ServerUrl) {
    $dialog = New-PairingDialog $ServerUrl
    try {
        if ($dialog.Form.ShowDialog() -ne [System.Windows.Forms.DialogResult]::OK) { return $null }
        return $dialog.CodeBox.Text.Trim()
    } finally {
        $dialog.CodeBox.Clear()
        $dialog.Form.Dispose()
    }
}

function Invoke-BundlePairing([string]$Code, [string]$ServerUrl, [string]$CaFile = $null) {
    $start = New-Object System.Diagnostics.ProcessStartInfo
    $start.FileName = $AgentPython
    $start.Arguments = '"' + (Join-Path $BundleRoot 'pair_from_dialog.py') + '" --state-dir "' + $StateDirectory + '" --server-url "' + $ServerUrl + '"'
    if ($CaFile) { $start.Arguments += ' --ca-file "' + $CaFile + '"' }
    $start.WorkingDirectory = $BundleRoot
    $start.UseShellExecute = $false
    $start.CreateNoWindow = $true
    $start.RedirectStandardInput = $true
    $start.RedirectStandardOutput = $true
    $start.RedirectStandardError = $true
    $start.StandardOutputEncoding = New-Object System.Text.UTF8Encoding($false)
    $start.StandardErrorEncoding = New-Object System.Text.UTF8Encoding($false)
    $process = New-Object System.Diagnostics.Process
    $process.StartInfo = $start
    try {
        [void]$process.Start()
        $stdout = $process.StandardOutput.ReadToEndAsync()
        $stderr = $process.StandardError.ReadToEndAsync()
        # 配对码只通过匿名stdin传递，不出现在进程参数、环境变量、文件或控制台日志。
        $process.StandardInput.WriteLine($Code)
        $process.StandardInput.Close()
        if (-not $process.WaitForExit(45000)) {
            & taskkill.exe /PID $process.Id /T /F | Out-Null
            throw '配对等待超时。请先查看中台是否已登记此电脑，保留原目录后联系维护人员。'
        }
        try { $result = $stdout.GetAwaiter().GetResult() | ConvertFrom-Json }
        catch { throw '配对程序没有返回有效结果，请保留执行端目录并联系维护人员。' }
        if (-not $result.ok -or $process.ExitCode -ne 0) {
            throw ($result.code + '：' + $result.message)
        }
        Write-Host ('已配对电脑：' + $result.device_name)
    } finally {
        $process.Dispose()
        $Code = $null
    }
}
