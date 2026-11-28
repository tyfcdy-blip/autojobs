"""真实 LAN TLS / 离线安装包 / Windows 执行闭环；业务数据仅在随机测试 schema。"""

from __future__ import annotations

import argparse
import json
import socket
import ssl
import subprocess
import sys
import time
import uuid
from contextlib import ExitStack
from pathlib import Path

import httpx
from m1a_fixture import ROOT
from platform_fixture import PlatformFixture

sys.path.insert(0, str(ROOT / "scripts"))
from build_lan_agent_bundle import build_bundle
from build_lan_examples import build_packages
from lan_host import provision

API_PORT = 18001
TLS_PORT = 18443
ORIGIN = f"http://127.0.0.1:{API_PORT}"


class LanFixture(PlatformFixture):
    def start_server(self) -> None:
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", API_PORT))
        self.server = subprocess.Popen(
            [sys.executable, "-m", "autojobs.cli", "serve", "--host", "127.0.0.1",
             "--port", str(API_PORT)], cwd=ROOT, env=self.environment,
            stdout=self.server_log, stderr=subprocess.STDOUT,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        with httpx.Client(timeout=1, trust_env=False) as client:
            deadline = time.monotonic() + 20
            while time.monotonic() < deadline:
                try:
                    if client.get(ORIGIN + "/api/auth/session").status_code == 401:
                        return
                except httpx.TransportError:
                    pass
                time.sleep(0.2)
        raise RuntimeError("隔离测试 API 启动失败")


def powershell(script: Path, log: Path, *, expected: int = 0, timeout: int = 120) -> None:
    # 后台控制台可能继承输出管道，用文件承接日志，不等待子进程关闭父进程的管道。
    with log.open("wb") as stream:
        process = subprocess.Popen(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
             "-File", str(script)], cwd=script.parent, stdout=stream, stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
        )
        try:
            exit_code = process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            subprocess.run(["taskkill", "/PID", str(process.pid), "/T", "/F"],
                           check=True, capture_output=True, timeout=15)
            process.wait(timeout=15)
            raise
    if exit_code != expected:
        raise RuntimeError(f"{script.name} 退出码 {exit_code}，详见 {log.name}")


def wait_run(client: httpx.Client, run_id: str, expected: str, *, timeout: int = 180) -> dict:
    deadline = time.monotonic() + timeout
    terminal = {"succeeded", "failed", "stopped", "cancelled", "timed_out", "queue_expired"}
    while time.monotonic() < deadline:
        response = client.get(f"/api/runs/{run_id}")
        response.raise_for_status()
        run = response.json()
        if run["state"] in terminal:
            if run["state"] != expected:
                raise RuntimeError(f"运行状态 {run['state']}，预期 {expected}：{run['message']}")
            return run
        time.sleep(0.5)
    raise RuntimeError("隔离测试任务未在规定时间内完成")


def run_pilot(host: str, evidence: Path) -> None:
    evidence.mkdir(parents=True, exist_ok=False)
    results: list[dict] = []
    with ExitStack() as stack:
        fixture = LanFixture(stack)
        (evidence / "fixture.json").write_text(json.dumps({"schema": fixture.schema}), encoding="utf-8")
        certs = evidence / "tls"
        provision(certs, host, TLS_PORT, ORIGIN)
        with socket.socket() as probe:
            probe.bind((host, TLS_PORT))
        gateway_log = stack.enter_context((evidence / "gateway.log").open("wb"))
        gateway = subprocess.Popen(
            [sys.executable, str(ROOT / "scripts/lan_host.py"), "--directory", str(certs), "serve"],
            cwd=ROOT, stdout=gateway_log, stderr=subprocess.STDOUT,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        stack.callback(fixture.stop_process, gateway)
        context = ssl.create_default_context(cafile=str(certs / "root-ca.pem"))
        tls_origin = f"https://{host}:{TLS_PORT}"
        tls_client = stack.enter_context(httpx.Client(base_url=tls_origin, verify=context,
                                                     trust_env=False, timeout=5))
        deadline = time.monotonic() + 15
        while True:
            try:
                if tls_client.get("/health").status_code == 200:
                    break
            except httpx.TransportError:
                pass
            if time.monotonic() > deadline:
                raise RuntimeError("隔离 TLS 入口未就绪")
            time.sleep(0.2)
        assert tls_client.get("/api/tasks").status_code == 404
        assert tls_client.get("/api/agent/self").status_code == 401
        client = stack.enter_context(httpx.Client(base_url=ORIGIN, trust_env=False, timeout=10,
                                                  headers={"Origin": "http://127.0.0.1:5173"}))
        login = client.post("/api/auth/login", json={"username": fixture.username,
                                                   "password": fixture.password})
        login.raise_for_status()
        client.headers["X-CSRF-Token"] = login.json()["csrf_token"]
        bundle = evidence / "AutoJobs-Agent-Test"
        build_bundle(wheelhouse=ROOT / "data/tmp/lan-wheelhouse", ca_file=certs / "root-ca.pem",
                     server_url=tls_origin, destination=bundle)
        # 无交互终端必须拒绝读取配对码；此前的真实离线安装仍应完成，可续接配对。
        powershell(bundle / "start.ps1", evidence / "01-offline-install.log", expected=1)
        assert (bundle / ".installed.json").is_file()
        assert not (bundle / "state/registration.dpapi").exists()
        python = bundle / ".venv/Scripts/python.exe"
        pairing = client.post("/api/devices/pairing-codes", json={"name": "隔离 LAN 安装包验证"})
        pairing.raise_for_status()
        # 配对码仅经子进程 stdin 传递，不写命令参数、日志或交付包。
        pair_code = (
            "import json,sys; from pathlib import Path; "
            "from autojobs_agent.cloud.pairing import pair_device; r=json.load(sys.stdin); "
            "s=pair_device(Path(r['state']),r['url'],lambda:r['code'],ca_file=Path(r['ca'])); "
            "print(s['device_id'])"
        )
        paired = subprocess.run([str(python), "-c", pair_code], input=json.dumps({
            "state": str(bundle / "state"), "url": tls_origin,
            "code": pairing.json()["code"], "ca": str(certs / "root-ca.pem"),
        }), text=True, encoding="utf-8", capture_output=True, timeout=30, check=False)
        if paired.returncode:
            raise RuntimeError("安装包 Python 的真实 TLS 配对失败，秘密未输出")
        device_id = paired.stdout.strip()

        def stop_bundle() -> None:
            record_path = bundle / "worker-process.json"
            if record_path.exists():
                # 仅测试失败清理本夹具的进程树；正常流程使用停止入口并验证优雅退出。
                cleanup = evidence / "cleanup-worker.ps1"
                cleanup.write_text('''param([string]$RecordFile)
$ErrorActionPreference = 'Stop'
$record = Get-Content -LiteralPath $RecordFile -Raw -Encoding UTF8 | ConvertFrom-Json
$process = Get-Process -Id $record.pid -ErrorAction SilentlyContinue
if (-not $process) { exit 0 }
if ($process.StartTime.ToUniversalTime().Ticks.ToString() -ne $record.started_utc_ticks -or $process.Path -ne $record.executable) { throw 'Process identity mismatch' }
taskkill /PID $process.Id /T /F | Out-Null
exit $LASTEXITCODE
''', encoding="utf-8-sig")
                subprocess.run(["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
                                "-File", str(cleanup), str(record_path)],
                               check=True, capture_output=True, timeout=20)
        stack.callback(stop_bundle)
        powershell(bundle / "start.ps1", evidence / "02-start.log")
        first_record = json.loads((bundle / "worker-process.json").read_text(encoding="utf-8-sig"))
        powershell(bundle / "start.ps1", evidence / "03-repeat-start.log")
        assert first_record == json.loads((bundle / "worker-process.json").read_text(encoding="utf-8-sig"))
        results.append({"case": "L03", "result": "离线安装、配对、重复启动不增进程通过"})
        packages = build_packages(evidence / "examples")
        for package in packages:
            task = client.post("/api/tasks", json={
                "name": "LAN验证·" + package.stem, "device_id": device_id, "python": str(python),
                "queue_timeout_seconds": 300, "timeout_seconds": 120, "stop_grace_seconds": 3,
                "notify_success": False, "schedule_times": [], "schedule_enabled": False,
            })
            task.raise_for_status()
            task_id = task.json()["id"]
            upload = client.post(f"/api/tasks/{task_id}/versions?filename={package.name}",
                                 content=package.read_bytes(), headers={"Content-Type": "application/zip"})
            upload.raise_for_status()
            if "expected_failure" not in package.stem:
                prepare = client.post(f"/api/tasks/{task_id}/environment/prepare",
                                      json={"request_id": str(uuid.uuid4())})
                prepare.raise_for_status()
                prepared = wait_run(client, prepare.json()["id"], "succeeded", timeout=240)
                assert prepared["result"]["ready"] is True
            run = client.post(f"/api/tasks/{task_id}/runs", json={"request_id": str(uuid.uuid4())})
            run.raise_for_status()
            expected = "failed" if "expected_failure" in package.stem else "succeeded"
            finished = wait_run(client, run.json()["id"], expected)
            (evidence / f"{package.stem}.result.json").write_text(
                json.dumps(finished, ensure_ascii=False, indent=2), encoding="utf-8")
            results.append({"case": "L04/L05", "package": package.name, "state": finished["state"],
                            "message": finished["message"]})
        notifications = client.get("/api/notifications").json()["items"]
        assert any(notification["state"] == "unconfigured" for notification in notifications)
        powershell(bundle / "stop.ps1", evidence / "04-stop.log")
        powershell(bundle / "start.ps1", evidence / "05-restart.log")
        device = client.get(f"/api/devices/{device_id}").json()
        assert device["online"] is True
        powershell(bundle / "stop.ps1", evidence / "06-stop.log")
        results.append({"case": "L06", "result": "优雅停止、原身份重连通过"})
    (evidence / "results.json").write_text(json.dumps(results, ensure_ascii=False, indent=2),
                                          encoding="utf-8")
    print(json.dumps(results, ensure_ascii=False))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", required=True)
    parser.add_argument("--evidence", required=True, type=Path)
    args = parser.parse_args()
    run_pilot(args.host, args.evidence.resolve())
