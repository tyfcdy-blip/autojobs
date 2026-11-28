"""真实离线安装升级/回退、原身份重连和参数执行；仅使用随机测试库。"""

from __future__ import annotations

import argparse
import csv
import json
import shutil
import ssl
import subprocess
import sys
import time
import uuid
from contextlib import ExitStack
from pathlib import Path

import httpx
from verify_lan_pilot import ORIGIN, ROOT, TLS_PORT, LanFixture, powershell, wait_run

sys.path.insert(0, str(ROOT / "scripts"))
from build_lan_agent_bundle import build_bundle
from lan_host import provision


def overlay(source: Path, target: Path) -> None:
    # 只复制 builder 创建的干净包；用户状态、虚拟环境和安装标记不在其中。
    for entry in source.rglob("*"):
        if entry.is_file():
            relative = entry.relative_to(source)
            assert relative.parts[0] not in {"state", ".venv", ".installed.json"}
            destination = target / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(entry, destination)


def cleanup_worker(bundle: Path, evidence: Path) -> None:
    record = bundle / "worker-process.json"
    if not record.exists():
        return
    script = evidence / "cleanup-worker.ps1"
    script.write_text('''param([string]$RecordFile)
$ErrorActionPreference = 'Stop'
$record = Get-Content -LiteralPath $RecordFile -Raw -Encoding UTF8 | ConvertFrom-Json
$process = Get-Process -Id $record.pid -ErrorAction SilentlyContinue
if (-not $process) { exit 0 }
if ($process.StartTime.ToUniversalTime().Ticks.ToString() -ne $record.started_utc_ticks -or $process.Path -ne $record.executable) { throw 'Process identity mismatch' }
taskkill /PID $process.Id /T /F | Out-Null
exit $LASTEXITCODE
''', encoding="utf-8-sig")
    subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File",
                    str(script), str(record)], check=True, capture_output=True, timeout=20,
                   creationflags=subprocess.CREATE_NO_WINDOW)


def verify_upgrade(host: str, new_wheelhouse: Path, evidence: Path) -> None:
    evidence.mkdir(parents=True, exist_ok=False)
    results: list[dict[str, object]] = []
    with ExitStack() as stack:
        fixture = LanFixture(stack)
        certs = evidence / "tls"
        provision(certs, host, TLS_PORT, ORIGIN)
        gateway_log = stack.enter_context((evidence / "gateway.log").open("wb"))
        gateway = subprocess.Popen(
            [sys.executable, str(ROOT / "scripts/lan_host.py"), "--directory", str(certs), "serve"],
            cwd=ROOT, stdout=gateway_log, stderr=subprocess.STDOUT,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        stack.callback(fixture.stop_process, gateway)
        tls_origin = f"https://{host}:{TLS_PORT}"
        context = ssl.create_default_context(cafile=str(certs / "root-ca.pem"))
        probe = stack.enter_context(httpx.Client(base_url=tls_origin, verify=context, trust_env=False, timeout=1))
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            try:
                if probe.get("/health").status_code == 200:
                    break
            except httpx.TransportError:
                pass
            time.sleep(0.2)
        else:
            raise RuntimeError("隔离 TLS 入口未就绪")
        client = stack.enter_context(httpx.Client(base_url=ORIGIN, trust_env=False, timeout=10,
                                                  headers={"Origin": "http://127.0.0.1:5173"}))
        response = client.post("/api/auth/login", json={"username": fixture.username, "password": fixture.password})
        response.raise_for_status()
        client.headers["X-CSRF-Token"] = response.json()["csrf_token"]
        old_source, new_source, bundle = (evidence / name for name in ("old-source", "new-source", "installed"))
        for wheelhouse, destination in ((ROOT / "data/tmp/lan-wheelhouse", old_source), (new_wheelhouse, new_source)):
            build_bundle(wheelhouse=wheelhouse, ca_file=certs / "root-ca.pem", server_url=tls_origin, destination=destination)
        overlay(old_source, bundle)
        powershell(bundle / "start.ps1", evidence / "01-old-install.log", expected=1)
        python = bundle / ".venv/Scripts/python.exe"
        code = client.post("/api/devices/pairing-codes", json={"name": "参数升级隔离测试"})
        code.raise_for_status()
        pair_script = (
            "import json,sys; from pathlib import Path; from autojobs_agent.cloud.pairing import pair_device; "
            "r=json.load(sys.stdin); s=pair_device(Path(r['state']),r['url'],lambda:r['code'],ca_file=Path(r['ca'])); print(s['device_id'])"
        )
        paired = subprocess.run([str(python), "-c", pair_script], input=json.dumps({
            "state": str(bundle / "state"), "url": tls_origin, "code": code.json()["code"], "ca": str(certs / "root-ca.pem"),
        }), text=True, encoding="utf-8", capture_output=True, timeout=30, check=False)
        if paired.returncode:
            raise RuntimeError("隔离旧端配对失败，秘密未输出")
        device_id = paired.stdout.strip()
        def identity_fingerprint() -> str:
            # DPAPI 文件会随心跳序号改写；只比较稳定身份摘要，不输出凭据原文。
            script = (
                "import hashlib,sys; from pathlib import Path; "
                "from autojobs_agent.cloud.credentials import CredentialStore; "
                "r=CredentialStore(Path(sys.argv[1])).load(); "
                "print(hashlib.sha256(r.identity.model_dump_json().encode()).hexdigest())"
            )
            result = subprocess.run([str(python), "-c", script, str(bundle / "state")],
                                    text=True, capture_output=True, timeout=15, check=True)
            return result.stdout.strip()

        identity_hash = identity_fingerprint()
        stack.callback(cleanup_worker, bundle, evidence)

        def started(version: str, filename: str) -> None:
            powershell(bundle / "start.ps1", evidence / filename)
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline:
                device = client.get(f"/api/devices/{device_id}").json()
                if device["online"] and device["machine"]["agent_version"] == version:
                    break
                time.sleep(0.5)
            else:
                raise RuntimeError("升级后未收到预期版本心跳")
            assert identity_fingerprint() == identity_hash

        started("0.2.0", "02-old-start.log")
        parameters = [
            {"name": "input_dir", "kind": "input_directory", "value": str(fixture.parameter_input)},
            {"name": "output_file", "kind": "output_file", "value": str(fixture.parameter_output / "默认.csv")},
            {"name": "file_pattern", "kind": "string", "value": "part-*.csv"},
        ]
        configuration = {"name": "参数升级测试", "device_id": device_id, "python": str(python),
                         "queue_timeout_seconds": 120, "timeout_seconds": 30, "parameters": parameters}
        task = client.post("/api/tasks", json=configuration)
        task.raise_for_status()
        task_id = task.json()["id"]
        package = next(path for path in fixture.packages if path.stem == "05_parameter_csv_merge")
        upload = client.post(f"/api/tasks/{task_id}/versions?filename={package.name}", content=package.read_bytes(),
                             headers={"Content-Type": "application/zip"})
        upload.raise_for_status()
        refused = client.post(f"/api/tasks/{task_id}/runs", json={"request_id": str(uuid.uuid4())})
        assert refused.status_code == 409 and refused.json()["error"]["code"] == "AGENT_UPGRADE_REQUIRED"
        powershell(bundle / "stop.ps1", evidence / "03-old-stop.log")
        overlay(new_source, bundle)
        started("0.3.0", "04-upgrade-start.log")
        actual = [dict(parameter) for parameter in parameters]
        actual[1]["value"] = str(fixture.parameter_output / "本轮指定.csv")
        run = client.post(f"/api/tasks/{task_id}/runs", json={"request_id": str(uuid.uuid4()), "parameters": actual})
        run.raise_for_status()
        completed = wait_run(client, run.json()["id"], "succeeded")
        assert completed["parameters"] == actual
        with Path(actual[1]["value"]).open(encoding="utf-8-sig", newline="") as stream:
            assert len(list(csv.DictReader(stream))) == 4
        assert not Path(parameters[1]["value"]).exists()
        missing = [dict(parameter) for parameter in actual]
        missing[0]["value"] = str(fixture.parameter_input / "不存在")
        missing[1]["value"] = str(fixture.parameter_output / "不应生成.csv")
        failed = client.post(f"/api/tasks/{task_id}/runs", json={"request_id": str(uuid.uuid4()), "parameters": missing})
        failed.raise_for_status()
        failure = wait_run(client, failed.json()["id"], "failed")
        assert failure["error_code"] == "ENVIRONMENT_NOT_READY" and failure["result"]
        assert not Path(missing[1]["value"]).exists()
        results.append({"case": "U05/U06/U09", "status": "passed", "detail": "旧版拒绝参数，原身份升级后真实外部输入输出与缺项阻断通过"})
        powershell(bundle / "stop.ps1", evidence / "05-new-stop.log")
        overlay(old_source, bundle)
        started("0.2.0", "06-rollback-start.log")
        # 旧版本仍能接收无参数命令，不能把有参数配置静默丢掉。
        plain_task = client.post("/api/tasks", json={**configuration, "name": "回退无参兼容", "parameters": []})
        plain_task.raise_for_status()
        plain_id = plain_task.json()["id"]
        summary = next(path for path in fixture.packages if path.stem == "summary")
        client.post(f"/api/tasks/{plain_id}/versions?filename=summary.zip", content=summary.read_bytes(),
                    headers={"Content-Type": "application/zip"}).raise_for_status()
        plain_run = client.post(f"/api/tasks/{plain_id}/runs", json={"request_id": str(uuid.uuid4())})
        plain_run.raise_for_status()
        assert wait_run(client, plain_run.json()["id"], "succeeded")["parameters"] == []
        powershell(bundle / "stop.ps1", evidence / "07-rollback-stop.log")
        results.append({"case": "U09", "status": "passed", "detail": "回退0.2原身份保留，无参真实任务成功"})
    (evidence / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(results, ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", required=True)
    parser.add_argument("--wheelhouse", required=True, type=Path)
    parser.add_argument("--evidence", required=True, type=Path)
    options = parser.parse_args()
    verify_upgrade(options.host, options.wheelhouse.resolve(), options.evidence.resolve())
