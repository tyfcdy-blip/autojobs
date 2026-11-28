"""配对窗口的输入、取消和匿名管道；合成码不会访问真实中台。"""

from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
BUNDLE = ROOT / "scripts/lan_agent_bundle"
spec = importlib.util.spec_from_file_location("dialog_pairing", BUNDLE / "pair_from_dialog.py")
assert spec and spec.loader
helper = importlib.util.module_from_spec(spec)
spec.loader.exec_module(helper)


def ps_literal(path: Path) -> str:
    return "'" + str(path).replace("'", "''") + "'"


def run_ps(directory: Path, script: str) -> subprocess.CompletedProcess[str]:
    entry = directory / "probe.ps1"
    entry.write_text(script, encoding="utf-8-sig")
    return subprocess.run(["powershell.exe", "-NoProfile", "-STA", "-ExecutionPolicy", "Bypass",
                           "-File", str(entry)], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", check=False, timeout=25)


@pytest.mark.parametrize("code", ["", "C" * 42, "C" * 44, "C" * 21 + " " + "C" * 21,
                                  "C" * 42 + "\x16", "中" * 43])
def test_invalid_input_never_calls_pairing_or_leaks(monkeypatch, tmp_path, code):
    def forbidden(*args, **kwargs):
        raise AssertionError("非法输入不应发出配对请求")
    monkeypatch.setattr(helper, "pair_device", forbidden)
    result = helper.pair_from_input(code, tmp_path, "https://example.invalid", tmp_path / "ca.pem")
    assert result == {"ok": False, "code": "INVALID_PAIRING_CODE",
                      "message": "配对码应为43位英文字母、数字、短横线或下划线，请重新复制。"}
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("custom_ca", [True, False])
def test_valid_input_uses_original_pairing_and_trims_only_outer_space(monkeypatch, tmp_path, custom_ca):
    calls = []
    def paired(state_dir, server_url, read_code, *, ca_file):
        calls.append((state_dir, server_url, read_code(), ca_file))
        return {"device_name": "合成测试设备", "status": "paired"}
    monkeypatch.setattr(helper, "pair_device", paired)
    code = "Ab9_-" * 8 + "xyZ"
    ca_file = tmp_path / "ca.pem" if custom_ca else None
    result = helper.pair_from_input(" \r\n" + code + "\t", tmp_path,
                                    "https://example.invalid/autojobs", ca_file)
    assert calls == [(tmp_path, "https://example.invalid/autojobs", code, ca_file)]
    assert result["ok"] is True
    assert code not in json.dumps(result)


def test_server_rejection_stays_failure_without_input(monkeypatch, tmp_path):
    def rejected(*args, **kwargs):
        raise helper.CloudError("SERVER_REJECTED", "固定拒绝消息")
    monkeypatch.setattr(helper, "pair_device", rejected)
    result = helper.pair_from_input("C" * 43, tmp_path, "https://example.invalid", tmp_path / "ca.pem")
    assert result["ok"] is False and result["code"] == "SERVER_REJECTED"
    assert "C" * 43 not in json.dumps(result)


def test_invalid_machine_metadata_is_not_misreported_as_bad_code(monkeypatch, tmp_path):
    def invalid_machine():
        raise ValueError("synthetic private machine details")
    monkeypatch.setattr(helper, "machine_info", invalid_machine)
    result = helper.pair_from_input("C" * 43, tmp_path, "https://example.invalid", tmp_path / "ca.pem")
    assert result["code"] == "MACHINE_INFO_INVALID"
    assert "private" not in result["message"]


def test_helper_subprocess_rejects_overlong_pipe_without_files(tmp_path):
    result = subprocess.run([sys.executable, str(BUNDLE / "pair_from_dialog.py"),
                             "--state-dir", str(tmp_path), "--server-url", "https://example.invalid",
                             "--ca-file", str(tmp_path / "ca.pem")], input=b"C" * 5000,
                            capture_output=True, timeout=10, check=False)
    assert result.returncode == 2
    assert json.loads(result.stdout)["code"] == "INVALID_PAIRING_CODE"
    assert b"C" * 43 not in result.stdout + result.stderr
    assert not list(tmp_path.iterdir())


@pytest.mark.skipif(os.name != "nt", reason="原生WinForms需要Windows")
def test_native_dialog_count_mask_and_submit_boundary(tmp_path):
    result = run_ps(tmp_path, f"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
. {ps_literal(BUNDLE / 'pairing_dialog.ps1')}
$dialog = New-PairingDialog 'https://example.invalid'
try {{
    if ($dialog.Submit.Enabled -or -not $dialog.CodeBox.UseSystemPasswordChar) {{ throw 'Initial boundary failed' }}
    foreach ($value in @('', ('C' * 42), ('C' * 44), ('C' * 21 + ' ' + 'C' * 21), ('C' * 42 + [char]22), ('中' * 43))) {{
        $dialog.CodeBox.Text = $value
        if ($dialog.Submit.Enabled) {{ throw 'Invalid code enabled submission' }}
    }}
    $dialog.CodeBox.Text = ' ' + ('C' * 43) + ' '
    if (-not $dialog.Submit.Enabled -or $dialog.Hint.Text -notlike '*43 / 43*') {{ throw 'Valid input not accepted' }}
    $dialog.ShowCode.Checked = $true
    if ($dialog.CodeBox.UseSystemPasswordChar) {{ throw 'Show checkbox failed' }}
    $dialog.ShowCode.Checked = $false
    if (-not $dialog.CodeBox.UseSystemPasswordChar) {{ throw 'Mask checkbox failed' }}
    if ($dialog.Cancel.DialogResult -ne 'Cancel') {{ throw 'Cancel result failed' }}
    Write-Output 'DIALOG_BOUNDARIES_OK'
}} finally {{ $dialog.Form.Dispose() }}
""")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "DIALOG_BOUNDARIES_OK" in result.stdout


@pytest.mark.skipif(os.name != "nt", reason="真实PowerShell管道需要Windows")
@pytest.mark.parametrize("custom_ca", [False, True])
def test_real_powershell_pipe_has_no_secret_argument_or_output(tmp_path, custom_ca):
    stub = tmp_path / "pair_from_dialog.py"
    stub.write_text('''import json,sys
raw=sys.stdin.buffer.read(1024).decode('utf-8-sig').strip()
assert raw == 'C' * 43
assert raw not in ' '.join(sys.argv)
assert ('--ca-file' in sys.argv) == CUSTOM_CA
print(json.dumps({'ok':True,'device_name':'synthetic-device','status':'paired'}))
'''.replace('CUSTOM_CA', repr(custom_ca)), encoding="utf-8")
    result = run_ps(tmp_path, f"""
$ErrorActionPreference='Stop'
[Console]::OutputEncoding = New-Object System.Text.UTF8Encoding($false)
. {ps_literal(BUNDLE / 'pairing_dialog.ps1')}
$AgentPython = {ps_literal(Path(sys.executable))}
$BundleRoot = {ps_literal(tmp_path)}
$StateDirectory = Join-Path $BundleRoot 'state'
Invoke-BundlePairing ('C' * 43) 'https://example.invalid/autojobs' {ps_literal(tmp_path / 'ca.pem') if custom_ca else '$null'}
""")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "synthetic-device" in result.stdout
    assert "C" * 43 not in result.stdout + result.stderr
    assert not (tmp_path / "state").exists()
