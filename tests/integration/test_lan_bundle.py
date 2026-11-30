"""执行端交付边界测试；使用临时证书/合成 wheel 和独立控制台，不连接业务中台。"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import shutil
import sqlite3
import subprocess
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from zipfile import ZipFile

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

ROOT = Path(__file__).resolve().parents[2]
TEMPLATES = ROOT / "scripts/lan_agent_bundle"
WINDOWS_POWERSHELL = Path(os.environ.get("SystemRoot", "C:/Windows")) / "System32/WindowsPowerShell/v1.0/powershell.exe"
AGENT_PYTHON = ROOT / "apps/agent/.venv/Scripts/python.exe"


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


builder = load_module("lan_bundle_builder", ROOT / "scripts/build_lan_agent_bundle.py")
stopper = load_module("lan_bundle_stopper", TEMPLATES / "stop_worker.py")


def create_wheel(directory: Path, name: str, *, extra: str | None = None) -> Path:
    path = directory / f"{name}-0.1.0-py3-none-any.whl"
    with ZipFile(path, "w") as archive:
        archive.writestr(f"{name}-0.1.0.dist-info/METADATA", f"Metadata-Version: 2.1\nName: {name}\nVersion: 0.1.0\n")
        archive.writestr(f"{name}/__init__.py", "")
        if extra:
            archive.writestr(extra, "synthetic forbidden content")
    return path


@pytest.fixture
def bundle_inputs(tmp_path: Path) -> dict:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "AutoJobs synthetic bundle CA")])
    now = datetime.now(UTC)
    certificate = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
                   .public_key(key.public_key()).serial_number(x509.random_serial_number())
                   .not_valid_before(now - timedelta(minutes=1)).not_valid_after(now + timedelta(days=1))
                   .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
                   .sign(key, hashes.SHA256()))
    ca_file = tmp_path / "root-ca.pem"
    ca_file.write_bytes(certificate.public_bytes(serialization.Encoding.PEM))
    wheelhouse = tmp_path / "input-wheels"
    wheelhouse.mkdir()
    create_wheel(wheelhouse, "autojobs_agent")
    create_wheel(wheelhouse, "autojobs_protocol")
    return {"wheelhouse": wheelhouse, "ca_file": ca_file,
            "server_url": "https://192.168.1.5:8443", "destination": tmp_path / "delivery"}


def powershell(script: str, directory: Path, *, timeout: int = 30) -> subprocess.CompletedProcess:
    script_path = directory / ("probe-" + str(time.monotonic_ns()) + ".ps1")
    script_path.write_text(script, encoding="utf-8-sig")
    # Windows Start-Process 的后代可能继承调用器管道；日志使用文件，避免等待 EOF 阻塞测试。
    stdout_path, stderr_path = script_path.with_suffix(".out"), script_path.with_suffix(".err")
    command = [str(WINDOWS_POWERSHELL), "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(script_path)]
    with stdout_path.open("wb") as stdout, stderr_path.open("wb") as stderr:
        result = subprocess.run(command, stdout=stdout, stderr=stderr, timeout=timeout, check=False)
    return subprocess.CompletedProcess(command, result.returncode,
                                       stdout_path.read_text(encoding="utf-8", errors="replace"),
                                       stderr_path.read_text(encoding="utf-8", errors="replace"))


def ps_literal(path: Path) -> str:
    return "'" + str(path).replace("'", "''") + "'"


def test_bundle_has_only_explicit_payload_and_matching_hashes(bundle_inputs: dict) -> None:
    wheelhouse = bundle_inputs["wheelhouse"]
    (wheelhouse / "registration.dpapi").write_text("synthetic identity", encoding="ascii")
    (wheelhouse / "server-private.key").write_text("synthetic private key", encoding="ascii")
    archive, checksum = builder.build_bundle(**bundle_inputs)
    destination = bundle_inputs["destination"]
    expected = set(builder.TEMPLATE_FILES) | {"root-ca.pem", "bundle-config.json", "requirements-offline.txt", "SHA256SUMS.txt"}
    expected |= {"wheelhouse/" + path.name for path in wheelhouse.glob("*.whl")}
    actual = {path.relative_to(destination).as_posix() for path in destination.rglob("*") if path.is_file()}
    assert actual == expected
    assert checksum.read_text().split()[0] == hashlib.sha256(archive.read_bytes()).hexdigest()
    with ZipFile(archive) as contents:
        assert set(contents.namelist()) == {destination.name + "/" + name for name in expected}
    for line in (destination / "SHA256SUMS.txt").read_text(encoding="utf-8").splitlines():
        digest, relative = line.split("  ", 1)
        assert digest == hashlib.sha256((destination / relative).read_bytes()).hexdigest()
    for wheel in (destination / "wheelhouse").glob("*.whl"):
        assert f"./wheelhouse/{wheel.name} --hash=sha256:{builder.sha256(wheel)}" in (destination / "requirements-offline.txt").read_text()
    config = json.loads((destination / "bundle-config.json").read_text())
    assert config == {"format_version": 1, "server_url": "https://192.168.1.5:8443", "ca_mode": "custom"}


def test_bundle_preserves_full_dotted_release_name(bundle_inputs: dict) -> None:
    destination = bundle_inputs["destination"].with_name("AutoJobs-Agent-1.1.0-20261128")
    archive, checksum = builder.build_bundle(**{**bundle_inputs, "destination": destination})
    assert archive.name == "AutoJobs-Agent-1.1.0-20261128.zip"
    assert checksum.read_text().split("  ", 1)[1].strip() == archive.name


@pytest.mark.parametrize("origin", ["http://192.168.1.5:8000", "https://admin:secret@host", "https://host/a/../path", "https://host?token=secret", "https://host/#x", "https://host:0", "https://host:abc", "https://host\n", "https://host\\evil",
                                  "https://host/a//b", "https://host/a/%2e%2e/b", "https://host/a%2fb", "https://host/path?", "https://host/path#", "https://host/path\x7f"])
def test_builder_rejects_invalid_or_sensitive_origin(origin: str) -> None:
    with pytest.raises(ValueError):
        builder.validate_origin(origin)


def test_builder_rejects_private_key_and_leaves_no_output(bundle_inputs: dict) -> None:
    with bundle_inputs["ca_file"].open("a", encoding="ascii") as stream:
        stream.write("\n-----BEGIN PRIVATE KEY-----\nsynthetic\n-----END PRIVATE KEY-----\n")
    with pytest.raises(ValueError, match="私钥"):
        builder.build_bundle(**bundle_inputs)
    assert not bundle_inputs["destination"].exists()


@pytest.mark.parametrize("extra", ["../escape", "autojobs_agent/registration.dpapi", "autojobs_agent/private.key", "autojobs_agent/.env"])
def test_builder_rejects_sensitive_or_escaping_wheel(bundle_inputs: dict, extra: str) -> None:
    create_wheel(bundle_inputs["wheelhouse"], "autojobs_agent", extra=extra)
    with pytest.raises(ValueError, match="非法|敏感"):
        builder.build_bundle(**bundle_inputs)
    assert not bundle_inputs["destination"].exists()


def test_builder_rejects_duplicate_distributions(bundle_inputs: dict) -> None:
    duplicate = create_wheel(bundle_inputs["wheelhouse"].parent, "autojobs_agent")
    with pytest.raises(ValueError, match="重复"):
        builder.build_bundle(**bundle_inputs, wheels=(duplicate,))


def test_builder_preserves_existing_destination(bundle_inputs: dict) -> None:
    destination = bundle_inputs["destination"]
    destination.mkdir()
    sentinel = destination / "state.txt"
    sentinel.write_text("keep", encoding="ascii")
    with pytest.raises(ValueError, match="已存在"):
        builder.build_bundle(**bundle_inputs)
    assert sentinel.read_text() == "keep"


def test_cloud_bundle_uses_default_trust_and_has_no_ca(bundle_inputs: dict, tmp_path: Path) -> None:
    bundle_inputs.update(ca_file=None, server_url="https://example.invalid/autojobs/")
    builder.build_bundle(**bundle_inputs)
    target = bundle_inputs["destination"]
    assert not (target / "root-ca.pem").exists()
    config = json.loads((target / "bundle-config.json").read_text())
    assert config == {"format_version": 1, "server_url": "https://example.invalid/autojobs", "ca_mode": "default"}
    assert "root-ca.pem" not in (target / "SHA256SUMS.txt").read_text()
    previous = tmp_path / "previous-cloud"
    shutil.copytree(target, previous)
    (previous / "start.ps1").write_text("old launcher", encoding="utf-8-sig")
    assert builder.build_update(previous, target, tmp_path / "cloud-update.zip").is_file()
    (previous / "root-ca.pem").write_text("old CA", encoding="ascii")
    with pytest.raises(ValueError, match="CA"):
        builder.build_update(previous, target, tmp_path / "refused-update.zip")


@pytest.mark.skipif(os.name != "nt", reason="原始URL和证书模式由真实PowerShell验证")
def test_powershell_prefix_validation_and_certificate_modes(tmp_path: Path) -> None:
    script = f"""
. {ps_literal(TEMPLATES / 'common.ps1')}
$BundleRoot = {ps_literal(tmp_path)}
$configFile = Join-Path $BundleRoot 'bundle-config.json'
function Write-Config([string]$Url, [string]$Mode = 'default') {{
    @{{format_version=1; server_url=$Url; ca_mode=$Mode}} | ConvertTo-Json | Set-Content -LiteralPath $configFile -Encoding UTF8
}}
foreach ($url in @('https://example.invalid', 'https://example.invalid/autojobs', 'https://example.invalid/team/AutoJobs-1/')) {{
    Write-Config $url
    $config = Read-BundleConfig
    if ($null -ne (Get-BundleCaFile $config)) {{ throw 'Default trust changed' }}
}}
foreach ($url in @('https://example.invalid/a/../b', 'https://example.invalid/a/./b', 'https://example.invalid/a//b',
    'https://example.invalid/%2e%2e/b', 'https://example.invalid/a%2fb', 'https://example.invalid/a?x',
    'https://example.invalid/a#x', 'https://user:pass@example.invalid/a', 'https://@example.invalid/a', 'http://example.invalid/a',
    'https://example.invalid/a\\b', 'https://example.invalid/a;other', 'https://example.invalid:0/a',
    ('https://example.invalid/a' + [char]127))) {{
    Write-Config $url
    $rejected = $false
    try {{ [void](Read-BundleConfig) }} catch {{ $rejected = $true }}
    if (-not $rejected) {{ throw ('Unsafe input accepted: ' + $url) }}
}}
$caPath = Join-Path $BundleRoot 'root-ca.pem'
Write-Config 'https://example.invalid/autojobs' 'custom'
$rejected=$false
try {{ Get-BundleCaFile (Read-BundleConfig) }} catch {{ $rejected=$true }}
if (-not $rejected) {{ throw 'Missing custom CA accepted' }}
'synthetic test CA' | Set-Content -LiteralPath $caPath -Encoding ASCII
if ((Get-BundleCaFile (Read-BundleConfig)) -ne $caPath) {{ throw 'Custom CA not selected' }}
@{{format_version=1;server_url='https://example.invalid'}} | ConvertTo-Json | Set-Content -LiteralPath $configFile -Encoding UTF8
if ((Get-BundleCaFile (Read-BundleConfig)) -ne $caPath) {{ throw 'Legacy CA not selected' }}
Write-Config 'https://example.invalid/autojobs'
$rejected=$false
try {{ Get-BundleCaFile (Read-BundleConfig) }} catch {{ $rejected=$true }}
if (-not $rejected) {{ throw 'Stale CA accepted by public bundle' }}
Write-Config 'https://example.invalid/autojobs' 'invalid'
$rejected=$false
try {{ Read-BundleConfig }} catch {{ $rejected=$true }}
if (-not $rejected) {{ throw 'Unknown CA mode accepted' }}
Write-Output 'PREFIX_TRUST_BOUNDARIES_OK'
"""
    result = powershell(script, tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "PREFIX_TRUST_BOUNDARIES_OK" in result.stdout


def test_launcher_update_preserves_installed_state_and_verifies_hashes(bundle_inputs: dict, tmp_path: Path) -> None:
    builder.build_bundle(**bundle_inputs)
    updated = bundle_inputs["destination"]
    previous = tmp_path / "previous"
    shutil.copytree(updated, previous)
    (previous / "start.ps1").write_text("previous launcher", encoding="utf-8-sig")
    (previous / "pairing_dialog.ps1").unlink()
    (previous / "pair_from_dialog.py").unlink()
    (previous / "state").mkdir()
    (previous / ".venv").mkdir()
    (previous / "state/registration.dpapi").write_bytes(b"synthetic existing identity")
    (previous / ".venv/keep.txt").write_text("existing runtime", encoding="ascii")
    archive = builder.build_update(previous, updated, tmp_path / "update.zip")
    with ZipFile(archive) as payload:
        assert set(payload.namelist()) == {"start.ps1", "pairing_dialog.ps1", "pair_from_dialog.py", "SHA256SUMS.txt"}
        payload.extractall(previous)
    assert (previous / "state/registration.dpapi").read_bytes() == b"synthetic existing identity"
    assert (previous / ".venv/keep.txt").read_text() == "existing runtime"
    for line in (previous / "SHA256SUMS.txt").read_text(encoding="utf-8").splitlines():
        digest, name = line.split("  ", 1)
        assert hashlib.sha256((previous / name).read_bytes()).hexdigest() == digest


def test_launcher_update_rejects_different_endpoint(bundle_inputs: dict, tmp_path: Path) -> None:
    builder.build_bundle(**bundle_inputs)
    updated = bundle_inputs["destination"]
    previous = tmp_path / "previous"
    shutil.copytree(updated, previous)
    (previous / "bundle-config.json").write_text('{"server_url":"https://different.invalid"}', encoding="utf-8")
    with pytest.raises(ValueError, match="地址"):
        builder.build_update(previous, updated, tmp_path / "update.zip")
    assert not (tmp_path / "update.zip").exists()


@pytest.mark.skipif(os.name != "nt", reason="真实 PowerShell 5.1 兼容性只在 Windows 验证")
def test_powershell51_parsing_encoding_probe_and_lock(tmp_path: Path) -> None:
    for path in TEMPLATES.glob("*.ps1"):
        assert path.read_bytes().startswith(b"\xef\xbb\xbf"), path.name
    script = f"""
$ErrorActionPreference = 'Stop'
foreach ($path in Get-ChildItem -LiteralPath {ps_literal(TEMPLATES)} -Filter '*.ps1') {{
    $tokens = $null; $errors = $null
    [void][System.Management.Automation.Language.Parser]::ParseFile($path.FullName, [ref]$tokens, [ref]$errors)
    if ($errors.Count) {{ throw ($errors | Out-String) }}
}}
. {ps_literal(TEMPLATES / 'common.ps1')}
$details = Get-PythonDetails -Executable {ps_literal(AGENT_PYTHON)}
if (-not $details -or $details.version[1] -ne 12 -or $details.bits -ne 64) {{ throw 'Python detection failed' }}
$BundleRoot = {ps_literal(tmp_path)}
$first = Enter-LauncherLock
$rejected = $false
try {{ $second = Enter-LauncherLock; $second.Dispose() }} catch {{ $rejected = $true }} finally {{ $first.Dispose() }}
if (-not $rejected) {{ throw 'Concurrent launch was allowed' }}
Write-Output 'PS51_PARSE_PYTHON_LOCK_OK'
"""
    result = powershell(script, tmp_path)
    assert result.returncode == 0, result.stdout + result.stderr
    assert "PS51_PARSE_PYTHON_LOCK_OK" in result.stdout


@pytest.mark.skipif(os.name != "nt", reason="交付包校验使用真实 PowerShell")
def test_powershell_verifies_bundle_and_detects_tampering(bundle_inputs: dict, tmp_path: Path) -> None:
    builder.build_bundle(**bundle_inputs)
    destination = bundle_inputs["destination"]
    script = f". {ps_literal(destination / 'common.ps1')}\nTest-BundleIntegrity\nWrite-Output 'HASH_OK'"
    verified = powershell(script, tmp_path)
    assert verified.returncode == 0, verified.stdout + verified.stderr
    (destination / "root-ca.pem").write_text("tampered", encoding="ascii")
    rejected = powershell(script, tmp_path)
    assert rejected.returncode != 0


def test_stop_checks_all_queued_rows_not_only_recent_status(tmp_path: Path) -> None:
    with sqlite3.connect(tmp_path / "journal.sqlite3") as connection:
        connection.execute("CREATE TABLE runs (state TEXT)")
        connection.execute("INSERT INTO runs VALUES ('queued')")
        connection.executemany("INSERT INTO runs VALUES (?)", [("succeeded",)] * 60)
    with pytest.raises(ValueError, match="排队"):
        stopper.ensure_idle(tmp_path)
    with sqlite3.connect(tmp_path / "journal.sqlite3") as connection:
        connection.execute("UPDATE runs SET state='cancelled' WHERE state='queued'")
    stopper.ensure_idle(tmp_path)


@pytest.mark.skipif(os.name != "nt", reason="真实隐藏控制台仅 Windows 可验证")
def test_hidden_console_identity_busy_refusal_and_graceful_stop(tmp_path: Path) -> None:
    probe = tmp_path / "probe.py"
    probe.write_text("import os,signal,time,json\nsignal.signal(signal.SIGINT, lambda s,f: exit(0))\nprint(json.dumps({'pid':os.getpid()}),flush=True)\ntime.sleep(90)\n", encoding="utf-8")
    output, errors, record = tmp_path / "out.json", tmp_path / "err.txt", tmp_path / "process.json"
    script = f"""
$ErrorActionPreference = 'Stop'
$process = Start-Process -FilePath {ps_literal(AGENT_PYTHON)} -ArgumentList ('"' + {ps_literal(probe)} + '"') -WindowStyle Hidden -PassThru -RedirectStandardOutput {ps_literal(output)} -RedirectStandardError {ps_literal(errors)}
@{{pid=$process.Id; ticks=$process.StartTime.ToUniversalTime().Ticks.ToString(); executable=$process.Path}} | ConvertTo-Json | Set-Content -LiteralPath {ps_literal(record)} -Encoding UTF8
"""
    launched = powershell(script, tmp_path)
    assert launched.returncode == 0, launched.stdout + launched.stderr
    identity = json.loads(record.read_text(encoding="utf-8-sig"))
    def assert_alive() -> None:
        check = powershell(f"$ErrorActionPreference='Stop'; Get-Process -Id {identity['pid']} | Out-Null", tmp_path)
        assert check.returncode == 0, check.stdout + check.stderr

    try:
        deadline = time.monotonic() + 10
        while (not output.exists() or not output.read_text()) and time.monotonic() < deadline:
            time.sleep(0.1)
        worker_id = json.loads(output.read_text())["pid"]
        assert_alive()
        with sqlite3.connect(tmp_path / "journal.sqlite3") as connection:
            connection.execute("CREATE TABLE runs (state TEXT)")
        arguments = [str(AGENT_PYTHON), str(TEMPLATES / "stop_worker.py"), "--pid", str(identity["pid"]),
                     "--started-utc-ticks", identity["ticks"], "--executable", identity["executable"],
                     "--worker-pid", str(worker_id), "--state-dir", str(tmp_path)]
        wrong_identity = arguments.copy()
        wrong_identity[wrong_identity.index("--started-utc-ticks") + 1] = str(int(identity["ticks"]) + 1)
        rejected = subprocess.run(wrong_identity, timeout=10, check=False)
        assert rejected.returncode == 2
        assert_alive()
        with sqlite3.connect(tmp_path / "journal.sqlite3") as connection:
            connection.execute("INSERT INTO runs VALUES ('queued')")
        busy = subprocess.run(arguments, timeout=10, check=False)
        assert busy.returncode == 2
        assert_alive()
        with sqlite3.connect(tmp_path / "journal.sqlite3") as connection:
            connection.execute("DELETE FROM runs")
        stopped = subprocess.run(arguments, timeout=10, check=False)
        assert stopped.returncode == 0
        wait = powershell(f"""
$ErrorActionPreference='Stop'
foreach ($identity in @({identity['pid']}, {worker_id})) {{
    $process = Get-Process -Id $identity -ErrorAction SilentlyContinue
    if ($process -and -not $process.WaitForExit(10000)) {{ throw 'Process did not exit' }}
}}
""", tmp_path)
        assert wait.returncode == 0, wait.stdout + wait.stderr
    finally:
        # 仅回收本测试刚创建且启动时间仍匹配的进程树，不操作任何业务执行端。
        cleaned = powershell(f"""
$process = Get-Process -Id {identity['pid']} -ErrorAction SilentlyContinue
if ($process -and $process.StartTime.ToUniversalTime().Ticks.ToString() -eq '{identity['ticks']}') {{
    Get-CimInstance Win32_Process -Filter 'ParentProcessId = {identity['pid']}' | ForEach-Object {{ Stop-Process -Id $_.ProcessId -ErrorAction SilentlyContinue }}
    Stop-Process -Id $process.Id -ErrorAction SilentlyContinue
}}
""", tmp_path)
        assert cleaned.returncode == 0, cleaned.stdout + cleaned.stderr
