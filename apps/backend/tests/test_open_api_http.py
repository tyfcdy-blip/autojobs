"""真实TLS/PG/脚本子进程闭环；执行端监督边界用既有协议接收端隔离。"""

import json
import os
import shutil
import subprocess
import sys
import uuid
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

import httpx
import pytest
from conftest import PASSWORD, heartbeat_body
from starlette.staticfiles import StaticFiles
from test_mcp_http import (
    SKILL,
    authorize_operation,
    finish_operation,
)
from test_mcp_http import (
    https_stack as _https_stack,
)

https_stack = _https_stack


def test_https_external_trigger_script_result_and_edit_scope(
    https_stack: dict[str, Any], tmp_path: Path,
) -> None:
    stack, admin = https_stack, https_stack["admin"]
    paired = admin.post("devices/pairing-codes", json={"name": "api-http-device"}).json()
    machine = {"hostname": "api-http-device", "os_version": "Windows 11",
               "python_version": "3.12.7", "agent_version": "1.1.0"}
    registered = admin.post("agent/register", json={"pairing_code": paired["code"],
                                                   "machine": machine}).json()
    agent_headers = {"Authorization": "Bearer " + registered["device_token"]}
    heartbeat = heartbeat_body(1)
    heartbeat["machine"] = machine
    assert admin.post("agent/heartbeat", json=heartbeat, headers=agent_headers).status_code == 200
    source = tmp_path / "source"
    shutil.copytree(SKILL / "assets/task-template", source)
    archive, output = tmp_path / "api-task.zip", tmp_path / "output.txt"
    built = subprocess.run([sys.executable, str(SKILL / "scripts/build_task.py"), "--source",
                            str(source), "--file", "main.py", "--output", str(archive)],
                           capture_output=True, timeout=30, check=False)
    assert built.returncode == 0
    parameters = [{"name": "message", "kind": "string", "value": "外部API实际执行"},
                  {"name": "output_file", "kind": "output_file", "value": str(output)}]
    saved = admin.post("tasks", json={"name": "api-http-task", "device_id": registered["device_id"],
                         "python": sys.executable, "queue_timeout_seconds": 120,
                         "parameters": parameters})
    assert saved.status_code == 201
    task = saved.json()
    uploaded = admin.post(f"tasks/{task['id']}/versions?filename=task.zip", content=archive.read_bytes(),
                          headers={"Content-Type": "application/zip"})
    assert uploaded.status_code == 201
    version = uploaded.json()
    checked = admin.post(f"tasks/{task['id']}/environment/check",
                         json={"request_id": str(uuid.uuid4())}).json()
    authorize_operation(admin, checked, agent_headers)
    finish_operation(admin, checked, agent_headers, {"ready": True, "python": {"version": "3.12"},
                                                    "checks": []})
    token_input = {"name": "external-http", "allowed_task_ids": [task["id"]],
                   "scopes": ["runs:read", "runs:execute"], "expires_in_days": 90,
                   "data_scope": "personal"}
    issued = admin.post("api-tokens", json=token_input)
    assert issued.status_code == 201
    secret, record = issued.json()["token"], issued.json()["record"]
    base = stack["origin"] + "/autojobs/api/open/v1/"
    with httpx.Client(base_url=base, verify=stack["context"], trust_env=False,
                      headers={"Authorization": "Bearer " + secret}) as external:
        request = {"request_id": str(uuid.uuid4())}
        triggered = external.post(f"tasks/{task['id']}/runs", json=request)
        assert triggered.status_code == 202
        run = triggered.json()
        assert run["source"] == "api" and not run["finished"]
        assert external.get(urljoin(base, run["result_url"])).status_code == 202
        assert external.post(f"tasks/{task['id']}/runs", json=request).json()["run_id"] == run["run_id"]
        browser_run = admin.get(f"runs/{run['run_id']}").json()
        assert browser_run["source"] == "api" and browser_run["external_request_id"] == request["request_id"]
        check = admin.post(f"tasks/{task['id']}/environment/check", json={"request_id": str(uuid.uuid4())}).json()
        # 同机按原队列授权：先完成先提交的API运行，真实下载并运行已上传脚本。
        authorize_operation(admin, browser_run, agent_headers)
        package = admin.get(f"agent/packages/{version['id']}", headers=agent_headers)
        from autojobs_protocol.artifacts import extract_package
        execution = tmp_path / "execution"
        extract_package(package.content, execution)
        parameter_file, result_file = tmp_path / "parameters.json", tmp_path / "result.json"
        parameter_file.write_text(json.dumps({p["name"]: p["value"] for p in parameters}), encoding="utf-8")
        executed = subprocess.run([sys.executable, str(execution / "main.py")], cwd=execution,
            env={**os.environ, "AUTOJOBS_RUN_ID": run["run_id"],
                 "AUTOJOBS_PARAMETERS_PATH": str(parameter_file), "AUTOJOBS_RESULT_PATH": str(result_file)},
            capture_output=True, timeout=30, check=False)
        assert executed.returncode == 0 and output.read_text("utf-8") == "外部API实际执行\n"
        result = json.loads(result_file.read_text("utf-8"))
        finish_operation(admin, browser_run, agent_headers, result)
        changed = admin.put(f"api-tokens/{record['id']}", json={**token_input, "allowed_task_ids": []})
        assert changed.status_code == 200 and "token" not in changed.json()
        final = external.get(urljoin(base, run["result_url"]))
        assert final.status_code == 200 and final.json()["state"] == "succeeded"
        assert final.json()["result"]["status"] == "success"
        assert secret not in final.text and "logs" not in final.json()
        assert external.post(f"tasks/{task['id']}/runs", json={"request_id": str(uuid.uuid4())}).status_code == 403
        # 已排队的其他运行不因修改API白名单而取消；与原队列兼容。
        assert admin.get(f"runs/{check['id']}").json()["state"] == "queued"
        assert admin.post(f"api-tokens/{record['id']}/revoke", json={}).status_code == 200
        assert external.get(f"runs/{run['run_id']}/result").status_code == 401


def test_api_token_browser_create_edit_revoke(https_stack: dict[str, Any], tmp_path: Path) -> None:
    root = Path(__file__).resolve().parents[3]
    frontend = root / "apps/frontend/dist"
    node = shutil.which("node")
    if not node or not (frontend / "index.html").is_file():
        pytest.skip("需要Node/Edge和按/autojobs/构建的前端")
    stack, admin = https_stack, https_stack["admin"]
    pair = admin.post("devices/pairing-codes", json={"name": "api-ui-device"}).json()
    registered = admin.post("agent/register", json={"pairing_code": pair["code"], "machine": {
        "hostname": "api-ui", "os_version": "Windows 11", "python_version": "3.12.7",
        "agent_version": "1.1.0"}}).json()
    saved = admin.post("tasks", json={"name": "API浏览器合成任务", "device_id": registered["device_id"],
                                       "python": sys.executable, "queue_timeout_seconds": 120})
    assert saved.status_code == 201
    stack["app"].mount("/", StaticFiles(directory=frontend, html=True))
    runtime = tmp_path / "api-ui-private.json"
    runtime.write_text(json.dumps({"url": stack["origin"] + "/autojobs/", "username": "http_tester",
                                   "password": PASSWORD}), encoding="utf-8")
    try:
        result = subprocess.run([node, str(root / "tests/integration/api_access_browser.cjs")],
            env={**os.environ, "AUTOJOBS_API_UI_RUNTIME": str(runtime)}, capture_output=True,
            text=True, encoding="utf-8", timeout=120, check=False)
        assert result.returncode == 0, result.stdout + result.stderr
        assert json.loads(result.stdout.strip().splitlines()[-1])["passed"]
    finally:
        runtime.unlink(missing_ok=True)
