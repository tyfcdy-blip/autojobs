"""真实 HTTPS、PostgreSQL 与 Skill 上传链路；执行电脑协议使用隔离接收端。"""

import ipaddress
import json
import os
import shutil
import socket
import ssl
import subprocess
import sys
import threading
import time
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
import uvicorn
from conftest import PASSWORD, Clock, heartbeat_body
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from starlette.staticfiles import StaticFiles

from autojobs.control import tick
from autojobs.main import create_app
from autojobs.services.auth import create_admin
from autojobs.settings import Settings

ROOT = Path(__file__).resolve().parents[3]
SKILL = ROOT / "skills/autojobs-automation"


def certificate(directory: Path) -> tuple[Path, Path]:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "AutoJobs isolated MCP test")])
    now = datetime.now(UTC)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name)
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(minutes=5)).not_valid_after(now + timedelta(days=1))
            .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
            .add_extension(x509.SubjectAlternativeName([
                x509.IPAddress(ipaddress.ip_address("127.0.0.1")),
                x509.DNSName("localhost")]), critical=False)
            .sign(key, hashes.SHA256()))
    certificate_path, key_path = directory / "test-ca.pem", directory / "test.key"
    certificate_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    key_path.write_bytes(key.private_bytes(serialization.Encoding.PEM,
                                         serialization.PrivateFormat.PKCS8,
                                         serialization.NoEncryption()))
    return certificate_path, key_path


@pytest.fixture
def https_stack(config: Settings, clock: Clock, tmp_path: Path) -> Iterator[dict[str, Any]]:
    cert, key = certificate(tmp_path)
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    origin = f"https://127.0.0.1:{listener.getsockname()[1]}"
    settings = config.model_copy(update={"allowed_origins": [origin], "secure_cookies": True})
    app = create_app(settings, clock=clock)
    with app.state.database.sessions() as database:
        create_admin(database, "http_tester", PASSWORD, clock())

    async def prefix_proxy(scope: Any, receive: Any, send: Any) -> None:
        # 模拟已有 Nginx 去掉 /autojobs 前缀后的反代，不修改生产配置。
        if scope["type"] == "http" and scope["path"].startswith("/autojobs/"):
            scope = {**scope, "path": scope["path"][len("/autojobs"):],
                     "raw_path": scope["raw_path"][len(b"/autojobs"):]}
        await app(scope, receive, send)

    server = uvicorn.Server(uvicorn.Config(prefix_proxy, host="127.0.0.1", port=0,
                                          ssl_certfile=str(cert), ssl_keyfile=str(key),
                                          access_log=False, log_level="error",
                                          timeout_graceful_shutdown=3))
    worker = threading.Thread(target=lambda: server.run(sockets=[listener]), daemon=True)
    worker.start()
    try:
        for _ in range(100):
            if server.started:
                break
            if not worker.is_alive():
                raise RuntimeError("隔离 HTTPS 服务启动失败")
            time.sleep(0.05)
        assert server.started
        context = ssl.create_default_context(cafile=str(cert))
        with httpx.Client(base_url=origin + "/autojobs/api/", verify=context, trust_env=False,
                          follow_redirects=False, timeout=20,
                          headers={"Origin": origin}) as admin:
            login = admin.post("auth/login", json={"username": "http_tester", "password": PASSWORD})
            assert login.status_code == 200
            admin.headers["X-CSRF-Token"] = login.json()["csrf_token"]
            yield {"admin": admin, "app": app, "origin": origin, "certificate": cert,
                   "url": origin + "/autojobs/api/mcp/", "context": context, "clock": clock}
    finally:
        server.should_exit = True
        worker.join(timeout=10)
        listener.close()
        assert not worker.is_alive(), "隔离 HTTPS 服务未停止"


def rpc(stack: dict[str, Any], token: str, method: str, params: dict[str, Any]) -> dict[str, Any]:
    with httpx.Client(verify=stack["context"], trust_env=False, timeout=30) as client:
        response = client.post(stack["url"], headers={"Authorization": "Bearer " + token,
            "Accept": "application/json, text/event-stream", "MCP-Protocol-Version": "2025-06-18"},
            json={"jsonrpc": "2.0", "id": 1, "method": method, "params": params})
    assert response.status_code == 200, f"MCP HTTP {response.status_code}"
    body = response.json()
    assert "error" not in body, "MCP protocol error"
    return body["result"]


def tool(stack: dict[str, Any], token: str, tool_name: str, **arguments: Any) -> dict[str, Any]:
    result = rpc(stack, token, "tools/call", {"name": "autojobs_" + tool_name, "arguments": arguments})
    assert result.get("isError") is not True, f"MCP tool failed: {tool_name}"
    return result["structuredContent"]


def authorize_operation(admin: httpx.Client, run: dict[str, Any], headers: dict[str, str]) -> None:
    command = admin.get("agent/commands", headers=headers).json()["command"]
    assert command["run_id"] == run["id"]
    authorized = admin.post(f"agent/runs/{run['id']}/authorize", headers=headers, json={})
    assert authorized.json()["authorized"]


def finish_operation(admin: httpx.Client, run: dict[str, Any], headers: dict[str, str],
                     result: dict[str, Any]) -> None:
    event = admin.post(f"agent/runs/{run['id']}/events", headers=headers, json={
        "sequence": 1, "state": "succeeded", "detail": {"process_exited": True, "exit_code": 0,
            "message": "隔离 MCP 联调", "result": result}, "logs": "isolated-mcp-result\n"})
    assert event.status_code == 200


@pytest.mark.skipif(os.name != "nt", reason="本用例实际执行带 Windows 文件参数的示例脚本")
def test_https_skill_upload_execute_result_schedule_and_revoke(
    https_stack: dict[str, Any], tmp_path: Path,
) -> None:
    stack, admin = https_stack, https_stack["admin"]
    issued = admin.post("mcp-tokens", json={"name": "isolated-http", "profile": "operator"}).json()
    secret = issued["token"]
    initialized = rpc(stack, secret, "initialize", {"protocolVersion": "2025-06-18",
        "capabilities": {}, "clientInfo": {"name": "autojobs-http-test", "version": "2.0.0"}})
    assert initialized["serverInfo"]["version"] == "2.0.1"
    assert len(rpc(stack, secret, "tools/list", {})["tools"]) == 26
    paired = admin.post("devices/pairing-codes", json={"name": "isolated-http-device"}).json()
    machine = {"hostname": "isolated-http", "os_version": "Windows 11",
               "python_version": "3.12.7", "agent_version": "1.1.0"}
    registration = admin.post("agent/register", json={"pairing_code": paired["code"],
                                                       "machine": machine}).json()
    agent_headers = {"Authorization": "Bearer " + registration["device_token"]}
    heartbeat = heartbeat_body(1)
    heartbeat["machine"] = machine
    assert admin.post("agent/heartbeat", json=heartbeat, headers=agent_headers).status_code == 200

    template = tmp_path / "source"
    shutil.copytree(SKILL / "assets/task-template", template)
    bundle = tmp_path / "text-task.zip"
    built = subprocess.run([sys.executable, str(SKILL / "scripts/build_task.py"), "--source",
                            str(template), "--file", "main.py", "--output", str(bundle)],
                           capture_output=True, timeout=30)
    assert built.returncode == 0
    output = tmp_path / "业务输出.txt"
    parameters = [{"name": "message", "kind": "string", "value": "MCP实际写入测试"},
                  {"name": "output_file", "kind": "output_file", "value": str(output)}]
    task = tool(stack, secret, "create_task", configuration={"name": "MCP闭环隔离任务",
                "device_id": registration["device_id"], "python": str(Path(sys.executable)),
                "queue_timeout_seconds": 120, "parameters": parameters})
    # 真正执行交付给用户的 HTTPS 上传 helper；不向模型传递 base64 或秘密。
    environment = {**os.environ, "AUTOJOBS_MCP_TOKEN": secret}
    uploaded = subprocess.run([sys.executable, str(SKILL / "scripts/upload_task.py"),
        "--url", stack["url"], "--task-id", task["id"], "--file", str(bundle),
        "--ca-file", str(stack["certificate"])], env=environment,
        capture_output=True, text=True, encoding="utf-8", timeout=45)
    assert secret not in uploaded.stdout + uploaded.stderr
    assert uploaded.returncode == 0, uploaded.stdout
    version = json.loads(uploaded.stdout)["version"]
    assert tool(stack, secret, "get_task", task_id=task["id"])["current_version"]["id"] == version["id"]

    check = tool(stack, secret, "check_environment", task_id=task["id"], request_id=str(uuid.uuid4()))
    authorize_operation(admin, check, agent_headers)
    finish_operation(admin, check, agent_headers, {"ready": True, "python": {"version": "3.12"},
                                                 "checks": []})
    assert tool(stack, secret, "get_run", run_id=check["id"])["state"] == "succeeded"
    request_id = str(uuid.uuid4())
    run = tool(stack, secret, "run_task", task_id=task["id"], request_id=request_id)
    assert tool(stack, secret, "run_task", task_id=task["id"], request_id=request_id)["id"] == run["id"]
    authorize_operation(admin, run, agent_headers)
    # 本接收端从真实服务器下载包并执行模板；Windows Agent 的进程监督不由此用例冒充。
    package = admin.get(f"agent/packages/{version['id']}", headers=agent_headers)
    from autojobs_protocol.artifacts import extract_package
    execution = tmp_path / "execution"
    extract_package(package.content, execution)
    parameter_file, result_file = tmp_path / "parameters.json", tmp_path / "result.json"
    parameter_file.write_text(json.dumps({p["name"]: p["value"] for p in parameters}), encoding="utf-8")
    executed = subprocess.run([sys.executable, str(execution / "main.py")], cwd=execution,
        env={**os.environ, "AUTOJOBS_RUN_ID": run["id"], "AUTOJOBS_PARAMETERS_PATH": str(parameter_file),
             "AUTOJOBS_RESULT_PATH": str(result_file)}, capture_output=True, timeout=30)
    assert executed.returncode == 0 and output.read_text(encoding="utf-8") == "MCP实际写入测试\n"
    result = json.loads(result_file.read_text(encoding="utf-8"))
    assert result["status"] == "success"
    finish_operation(admin, run, agent_headers, result)
    final = tool(stack, secret, "get_run", run_id=run["id"])
    assert final["state"] == "succeeded" and final["logs"] == "isolated-mcp-result\n"

    current = tool(stack, secret, "get_task", task_id=task["id"])
    fields = ("name", "device_id", "python", "queue_timeout_seconds", "timeout_seconds",
              "stop_grace_seconds", "notify_success", "schedule_times", "schedule_mode",
              "schedule_cron", "schedule_enabled", "parameters")
    configuration = {key: current[key] for key in fields}
    configuration.update(schedule_mode="cron", schedule_cron="* * * * *", schedule_enabled=True)
    scheduled = tool(stack, secret, "update_task", task_id=task["id"], configuration=configuration)
    assert scheduled["next_scheduled_at"] is not None
    assert tool(stack, secret, "list_tasks", schedule="enabled")["total"] == 1
    # 即使客户端关闭，control 按已保存定时创建轮次；无需保持 MCP 会话。
    stack["clock"].advance(61)
    tick(stack["app"].state.database, stack["app"].state.settings, stack["clock"](), deliver=False)
    records = tool(stack, secret, "list_runs", task_id=task["id"])["items"]
    assert any(record["source"] == "schedule" for record in records)
    configuration["schedule_enabled"] = False
    paused = tool(stack, secret, "update_task", task_id=task["id"], configuration=configuration)
    assert not paused["schedule_enabled"]
    assert admin.post(f"mcp-tokens/{issued['record']['id']}/revoke", json={}).status_code == 200
    with httpx.Client(verify=stack["context"], trust_env=False) as client:
        denied = client.post(stack["url"], headers={"Authorization": "Bearer " + secret,
            "Accept": "application/json, text/event-stream"},
            json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}})
    assert denied.status_code == 401


def test_mcp_token_browser_lifecycle(https_stack: dict[str, Any], tmp_path: Path) -> None:
    frontend = ROOT / "apps/frontend/dist"
    if not (frontend / "index.html").is_file() or not shutil.which("node"):
        pytest.skip("需先按 /autojobs/ 基路径构建前端并安装 Node/Playwright/Edge")
    https_stack["app"].mount("/", StaticFiles(directory=frontend, html=True))
    evidence = Path(os.environ.get("AUTOJOBS_MCP_UI_EVIDENCE", str(tmp_path)))
    evidence.mkdir(parents=True, exist_ok=True)
    runtime = tmp_path / "ui-private.json"
    runtime.write_text(json.dumps({"url": https_stack["origin"] + "/autojobs/",
        "username": "http_tester", "password": PASSWORD, "evidence": str(evidence.resolve())}),
        encoding="utf-8")
    try:
        result = subprocess.run([shutil.which("node"), str(ROOT / "tests/integration/mcp_browser.cjs")],
            env={**os.environ, "AUTOJOBS_MCP_UI_RUNTIME": str(runtime)}, capture_output=True,
            text=True, encoding="utf-8", timeout=120)
        assert result.returncode == 0, result.stdout + result.stderr
        report = json.loads(result.stdout.strip().splitlines()[-1])
        assert report["passed"] and report["secret_not_persisted"]
        (evidence / "mcp-ui.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    finally:
        runtime.unlink(missing_ok=True)


def test_account_management_and_personal_scope_browser(
    https_stack: dict[str, Any], tmp_path: Path,
) -> None:
    frontend = ROOT / "apps/frontend/dist"
    if not (frontend / "index.html").is_file() or not shutil.which("node"):
        pytest.skip("需先按 /autojobs/ 构建前端并安装 Node/Playwright/Edge")
    https_stack["app"].mount("/", StaticFiles(directory=frontend, html=True))
    evidence = Path(os.environ.get("AUTOJOBS_ACCOUNT_UI_EVIDENCE", str(tmp_path)))
    evidence.mkdir(parents=True, exist_ok=True)
    runtime = tmp_path / "account-ui-private.json"
    runtime.write_text(json.dumps({"url": https_stack["origin"] + "/autojobs/",
        "username": "http_tester", "password": PASSWORD, "evidence": str(evidence.resolve())}),
        encoding="utf-8")
    try:
        result = subprocess.run([shutil.which("node"), str(ROOT / "tests/integration/accounts_browser.cjs")],
            env={**os.environ, "AUTOJOBS_ACCOUNT_UI_RUNTIME": str(runtime)}, capture_output=True,
            text=True, encoding="utf-8", timeout=120)
        assert result.returncode == 0, result.stdout + result.stderr
        report = json.loads(result.stdout.strip().splitlines()[-1])
        assert report["passed"] and not report["page_errors"]
        (evidence / "account-ui.json").write_text(json.dumps(report, ensure_ascii=False, indent=2),
                                                   encoding="utf-8")
    finally:
        runtime.unlink(missing_ok=True)
