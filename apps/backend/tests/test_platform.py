"""真实 PostgreSQL 运行链路；仅设备与钉钉网络边界用受控输入。"""

import io
import uuid
import zipfile
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import httpx
import pytest
from conftest import Clock, heartbeat_body, login, pair
from cryptography.fernet import Fernet
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select

from autojobs.control import tick
from autojobs.persistence.operations import Notification, NotificationChannel
from autojobs.services.notifications import send_one


def setup_task(client: TestClient) -> tuple[dict[str, Any], dict[str, str]]:
    login(client)
    device = pair(client)
    headers = {"Authorization": "Bearer " + device["device_token"]}
    assert (
        client.post("/api/agent/heartbeat", headers=headers, json=heartbeat_body(1)).status_code
        == 200
    )
    response = client.post(
        "/api/tasks",
        json={
            "name": "测试表格任务",
            "device_id": device["device_id"],
            "python": "C:\\Python312\\python.exe",
            "queue_timeout_seconds": 120,
        },
    )
    assert response.status_code == 201, response.text
    task = response.json()
    version = client.post(
        f"/api/tasks/{task['id']}/versions?filename=main.py",
        content=b"print('test')\n",
        headers={"Content-Type": "application/octet-stream"},
    )
    assert version.status_code == 201, version.text
    return client.get(f"/api/tasks/{task['id']}").json(), headers


def submit(
    client: TestClient, task: dict[str, Any], operation: str = "run", request_id: str | None = None
) -> dict[str, Any]:
    path = "runs" if operation == "run" else f"environment/{operation}"
    response = client.post(
        f"/api/tasks/{task['id']}/{path}", json={"request_id": request_id or str(uuid.uuid4())}
    )
    assert response.status_code == 201, response.text
    return response.json()


def authorize(client: TestClient, headers: dict[str, str], run: dict[str, Any]) -> None:
    assert (
        client.get("/api/agent/commands", headers=headers).json()["command"]["run_id"] == run["id"]
    )
    response = client.post(f"/api/agent/runs/{run['id']}/authorize", headers=headers, json={})
    assert response.status_code == 200 and response.json()["authorized"]


def final_event(run: dict[str, Any], state: str = "succeeded", sequence: int = 3) -> dict[str, Any]:
    return {
        "sequence": sequence,
        "state": state,
        "detail": {
            "message": "真实设备协议测试",
            "exit_code": 0,
            "process_exited": True,
            "result": {
                "protocol_version": "0.1",
                "run_id": run["id"],
                "status": "success" if state == "succeeded" else "failed",
                "message": "完成",
                "result": {"rows": 3},
            },
        },
        "logs": "测试输出\n",
    }


def test_upload_run_result_and_no_success_notice(client: TestClient, app: FastAPI) -> None:
    task, headers = setup_task(client)
    run = submit(client, task)
    authorize(client, headers, run)
    event = final_event(run)
    event["detail"]["result"]["message"] = "第一步完成\n第二步完成\t数据已保存"
    endpoint = f"/api/agent/runs/{run['id']}/events"
    assert client.post(endpoint, json=event, headers=headers).status_code == 200
    assert client.post(endpoint, json=event, headers=headers).status_code == 200
    result = client.get(f"/api/runs/{run['id']}").json()
    assert result["state"] == "succeeded" and result["result"]["result"]["rows"] == 3
    assert result["logs"] == "测试输出\n"
    assert client.get("/api/task-overview").json()["runs_succeeded"] == 1
    assert client.get("/api/notifications").json()["total"] == 0
    changed = {**event, "logs": "不同输出"}
    assert client.post(endpoint, json=changed, headers=headers).status_code == 409
    assert client.get("/api/agent/commands", headers=headers).json() == {"command": None}


@pytest.mark.parametrize(
    "change",
    [
        {"queue_timeout_seconds": 0},
        {"timeout_seconds": -1},
        {"python": "python"},
        {"schedule_times": ["25:01"]},
        {"schedule_times": ["08:00", "08:00"]},
        {"name": " "},
        {"stop_grace_seconds": 301},
        {"extra": True},
    ],
)
def test_task_validation(client: TestClient, change: dict[str, Any]) -> None:
    task, _ = setup_task(client)
    body = {key: task[key] for key in ("name", "device_id", "python", "queue_timeout_seconds")}
    assert client.post("/api/tasks", json={**body, **change}).status_code == 422


def test_version_immutable_and_run_snapshot(client: TestClient) -> None:
    task, headers = setup_task(client)
    run = submit(client, task)
    first_version = task["current_version"]["id"]
    assert (
        client.post(
            f"/api/tasks/{task['id']}/versions?filename=new.py",
            content=b"print(2)",
            headers={"Content-Type": "application/octet-stream"},
        ).status_code
        == 201
    )
    command = client.get("/api/agent/commands", headers=headers).json()["command"]
    assert command["version_id"] == first_version
    download = client.get("/api/agent/packages/" + first_version, headers=headers)
    assert download.status_code == 200 and b"main.py" in download.content
    assert client.get(f"/api/tasks/{task['id']}/versions").json()["total"] == 2
    assert client.get(f"/api/runs/{run['id']}").json()["version_id"] == first_version


@pytest.mark.parametrize("name", ["../evil.py", "C:/evil.py", "CON", "folder/../evil.py"])
def test_unsafe_zip_rejected(client: TestClient, name: str) -> None:
    task, _ = setup_task(client)
    content = io.BytesIO()
    with zipfile.ZipFile(content, "w") as archive:
        archive.writestr(name, "bad")
    response = client.post(
        f"/api/tasks/{task['id']}/versions?filename=bad.zip",
        content=content.getvalue(),
        headers={"Content-Type": "application/zip"},
    )
    assert response.status_code == 422
    assert client.get(f"/api/tasks/{task['id']}/versions").json()["total"] == 1


def test_queue_cancel_stop_and_idempotency(client: TestClient) -> None:
    task, headers = setup_task(client)
    request_id = str(uuid.uuid4())
    first = submit(client, task, request_id=request_id)
    assert submit(client, task, request_id=request_id)["id"] == first["id"]
    second = submit(client, task)
    assert client.post(f"/api/runs/{second['id']}/cancel", json={}).json()["state"] == "cancelled"
    authorize(client, headers, first)
    assert client.post(f"/api/runs/{first['id']}/cancel", json={}).status_code == 409
    assert client.post(f"/api/runs/{first['id']}/stop", json={}).json()["state"] == "stopping"
    assert client.get(f"/api/agent/runs/{first['id']}", headers=headers).json()["stop_requested"]
    event = final_event(first, "stopped")
    assert (
        client.post(
            f"/api/agent/runs/{first['id']}/events", headers=headers, json=event
        ).status_code
        == 200
    )
    assert client.get(f"/api/runs/{first['id']}").json()["state"] == "stopped"


def test_cancel_before_authorization_cannot_start(client: TestClient) -> None:
    task, headers = setup_task(client)
    run = submit(client, task)
    client.get("/api/agent/commands", headers=headers)
    assert client.post(f"/api/runs/{run['id']}/cancel", json={}).status_code == 200
    assert not client.post(
        f"/api/agent/runs/{run['id']}/authorize", headers=headers, json={}
    ).json()["authorized"]


def test_device_cannot_get_other_task_or_events(client: TestClient) -> None:
    task, _ = setup_task(client)
    run = submit(client, task)
    other = pair(client, "other")
    headers = {"Authorization": "Bearer " + other["device_token"]}
    for path in (
        f"/api/agent/packages/{task['current_version']['id']}",
        f"/api/agent/runs/{run['id']}",
    ):
        assert client.get(path, headers=headers).status_code == 404
    assert (
        client.post(
            f"/api/agent/runs/{run['id']}/events", headers=headers, json=final_event(run)
        ).status_code
        == 404
    )


def test_online_authorized_run_never_expires_from_queue(
    client: TestClient, app: FastAPI, clock: Clock
) -> None:
    task, headers = setup_task(client)
    first, second = submit(client, task), submit(client, task)
    authorize(client, headers, first)
    clock.advance(121)
    tick(app.state.database, app.state.settings, clock())
    assert client.get(f"/api/runs/{first['id']}").json()["state"] == "reconciling"
    assert client.get(f"/api/runs/{second['id']}").json()["state"] == "queue_expired"
    assert (
        client.get("/api/agent/commands", headers=headers).json()["command"]["run_id"]
        == first["id"]
    )
    assert client.get("/api/notifications").json()["total"] >= 2


def test_invalid_success_and_late_event(client: TestClient) -> None:
    task, headers = setup_task(client)
    run = submit(client, task)
    authorize(client, headers, run)
    path = f"/api/agent/runs/{run['id']}/events"
    wrong = final_event(run)
    wrong["detail"]["process_exited"] = False
    assert client.post(path, headers=headers, json=wrong).status_code == 422
    wrong["detail"]["process_exited"] = True
    wrong["detail"]["exit_code"] = 1
    assert client.post(path, headers=headers, json=wrong).status_code == 422
    assert client.post(path, headers=headers, json=final_event(run)).status_code == 200
    assert (
        client.post(
            path, headers=headers, json={"sequence": 2, "state": "running", "detail": {}}
        ).status_code
        == 200
    )
    assert client.get(f"/api/runs/{run['id']}").json()["state"] == "succeeded"


def test_environment_prepare_uses_independent_timeout_and_binds_version(client: TestClient) -> None:
    task, headers = setup_task(client)
    run = submit(client, task, "prepare")
    command = client.get("/api/agent/commands", headers=headers).json()["command"]
    assert command["timeout_seconds"] == 900
    authorize(client, headers, run)
    event = final_event(run)
    event["detail"]["result"] = {"ready": True, "python": "C:\\managed\\python.exe", "checks": []}
    assert (
        client.post(f"/api/agent/runs/{run['id']}/events", headers=headers, json=event).status_code
        == 200
    )
    task = client.get(f"/api/tasks/{task['id']}").json()
    assert task["environment"]["prepared_python"] == "C:\\managed\\python.exe"
    submit(client, task)
    assert (
        client.get("/api/agent/commands", headers=headers).json()["command"]["python"]
        == "C:\\managed\\python.exe"
    )


def test_prepared_environment_check_uses_managed_python(client: TestClient) -> None:
    task, headers = setup_task(client)
    prepare = submit(client, task, "prepare")
    authorize(client, headers, prepare)
    event = final_event(prepare)
    event["detail"]["result"] = {"ready": True, "python": "C:\\managed\\python.exe"}
    assert (
        client.post(
            f"/api/agent/runs/{prepare['id']}/events", headers=headers, json=event
        ).status_code
        == 200
    )
    check = submit(client, task, "check")
    command = client.get("/api/agent/commands", headers=headers).json()["command"]
    assert command["python"] == "C:\\managed\\python.exe"
    authorize(client, headers, check)
    event = final_event(check)
    event["detail"]["result"] = {"ready": True, "python": {"version": "3.12"}, "checks": []}
    assert (
        client.post(
            f"/api/agent/runs/{check['id']}/events", headers=headers, json=event
        ).status_code
        == 200
    )
    environment = client.get(f"/api/tasks/{task['id']}").json()["environment"]
    assert (
        environment["run_id"] == check["id"]
        and environment["prepared_python"] == "C:\\managed\\python.exe"
    )


@pytest.mark.parametrize(
    "change", ["boolean_exit", "missing_protocol", "missing_result", "missing_message"]
)
def test_success_strict_contract(client: TestClient, change: str) -> None:
    task, headers = setup_task(client)
    run = submit(client, task)
    authorize(client, headers, run)
    event = final_event(run)
    if change == "boolean_exit":
        event["detail"]["exit_code"] = False
    else:
        key = {
            "missing_protocol": "protocol_version",
            "missing_result": "result",
            "missing_message": "message",
        }[change]
        del event["detail"]["result"][key]
    assert (
        client.post(f"/api/agent/runs/{run['id']}/events", headers=headers, json=event).status_code
        == 422
    )


@pytest.mark.parametrize(
    "result",
    [
        {"ready": False, "python": "C:\\env\\python.exe"},
        {"ready": True, "python": "python"},
        {"ready": 1, "python": "C:\\env\\python.exe"},
    ],
)
def test_environment_success_requires_ready_and_absolute_python(
    client: TestClient, result: dict[str, Any]
) -> None:
    task, headers = setup_task(client)
    run = submit(client, task, "prepare")
    authorize(client, headers, run)
    event = final_event(run)
    event["detail"]["result"] = result
    assert (
        client.post(f"/api/agent/runs/{run['id']}/events", headers=headers, json=event).status_code
        == 422
    )


@pytest.mark.parametrize(
    "payload", [b"[]", b"null", b'{"errcode":false}', b"not json", b"x" * 65537]
)
def test_malformed_robot_response_is_recorded_not_control_crash(
    client: TestClient, app: FastAPI, clock: Clock, payload: bytes
) -> None:
    login(client)
    app.state.settings.notification_key = SecretStr(Fernet.generate_key().decode())
    channel = client.post(
        "/api/notifications/channels",
        json={
            "name": "robot",
            "webhook": "https://oapi.dingtalk.com/robot/send?access_token=" + "a" * 64,
        },
    ).json()
    client.post(f"/api/notifications/channels/{channel['id']}/test", json={})
    with app.state.database.sessions() as db:
        assert send_one(
            db,
            app.state.settings,
            clock(),
            httpx.MockTransport(lambda request: httpx.Response(200, content=payload)),
        )
    notice = client.get("/api/notifications").json()["items"][0]
    assert notice["state"] == "pending" and notice["attempts"] == 1


def test_daily_schedule_pause_and_missed_not_replayed(
    client: TestClient, app: FastAPI, clock: Clock
) -> None:
    task, _ = setup_task(client)
    body = {key: task[key] for key in ("name", "device_id", "python", "queue_timeout_seconds")}
    body.update(schedule_times=["08:01", "08:03"], schedule_enabled=True)
    response = client.put(f"/api/tasks/{task['id']}", json=body)
    assert response.status_code == 200
    clock.advance(60)
    tick(app.state.database, app.state.settings, clock())
    tick(app.state.database, app.state.settings, clock())
    assert client.get("/api/runs").json()["total"] == 1
    clock.advance(400)
    tick(app.state.database, app.state.settings, clock())
    records = client.get("/api/runs").json()["items"]
    assert len(records) == 2 and "missed" in {run["state"] for run in records}
    body["schedule_enabled"] = False
    assert client.put(f"/api/tasks/{task['id']}", json=body).json()["next_scheduled_at"] is None


def test_concurrent_claims_return_same_run(client: TestClient, app: FastAPI) -> None:
    task, headers = setup_task(client)
    first, second = submit(client, task), submit(client, task)

    def claim() -> str:
        with TestClient(app, headers=headers) as agent:
            return agent.get("/api/agent/commands").json()["command"]["run_id"]

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert list(pool.map(lambda _: claim(), range(2))) == [first["id"], first["id"]]
    assert client.get(f"/api/runs/{second['id']}").json()["state"] == "queued"


def test_robot_encrypted_business_failure_retries_and_redaction(
    client: TestClient, app: FastAPI, clock: Clock
) -> None:
    login(client)
    app.state.settings.notification_key = SecretStr(Fernet.generate_key().decode())
    webhook = "https://oapi.dingtalk.com/robot/send?access_token=" + "a" * 64
    response = client.post(
        "/api/notifications/channels",
        json={"name": "测试机器人", "webhook": webhook, "secret": "SEC_test_signature"},
    )
    assert (
        response.status_code == 201
        and webhook not in response.text
        and "SEC_test" not in response.text
    )
    channel = response.json()
    with app.state.database.sessions() as db:
        saved = db.get(NotificationChannel, channel["id"])
        assert saved and webhook not in saved.encrypted
    client.post(f"/api/notifications/channels/{channel['id']}/test", json={})
    seen: list[httpx.Request] = []

    def reject(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        assert "sign" in request.url.params and "access_token" in request.url.params
        return httpx.Response(200, json={"errcode": 310000})

    for _ in range(3):
        with app.state.database.sessions() as db:
            assert send_one(db, app.state.settings, clock(), httpx.MockTransport(reject))
        clock.advance(60)
    notice = client.get("/api/notifications").json()["items"][0]
    assert notice["state"] == "failed" and notice["attempts"] == 3
    assert len(seen) == 3 and "access_token" not in notice["last_error"]


@pytest.mark.parametrize(
    "url",
    [
        "http://oapi.dingtalk.com/robot/send?access_token=abc",
        "https://127.0.0.1/x",
        "https://oapi.dingtalk.com.evil/robot/send?access_token=abcd",
        "https://oapi.dingtalk.com/other?access_token=" + "a" * 64,
    ],
)
def test_robot_rejects_arbitrary_urls(client: TestClient, app: FastAPI, url: str) -> None:
    login(client)
    app.state.settings.notification_key = SecretStr(Fernet.generate_key().decode())
    assert (
        client.post("/api/notifications/channels", json={"name": "bad", "webhook": url}).status_code
        == 422
    )


def test_robot_success_and_offline_dedup(client: TestClient, app: FastAPI, clock: Clock) -> None:
    task, _ = setup_task(client)
    app.state.settings.notification_key = SecretStr(Fernet.generate_key().decode())
    client.post(
        "/api/notifications/channels",
        json={
            "name": "robot",
            "webhook": "https://oapi.dingtalk.com/robot/send?access_token=" + "a" * 64,
        },
    )
    # control发送被独立验证，离线扫描此处使用未配置通道避免真实网络。
    with app.state.database.sessions() as db:
        channel = db.scalar(select(NotificationChannel))
        assert channel
        channel.enabled = False
        db.commit()
    clock.advance(61)
    tick(app.state.database, app.state.settings, clock())
    tick(app.state.database, app.state.settings, clock())
    assert client.get("/api/notifications").json()["total"] == 1
    with app.state.database.sessions() as db:
        channel = db.scalar(select(NotificationChannel))
        assert channel
        channel.enabled = True
        notice = db.scalar(select(Notification))
        assert notice
        notice.channel_id, notice.state = channel.id, "pending"
        db.commit()
        received = []
        assert send_one(db, app.state.settings, clock(), httpx.MockTransport(
            lambda request: received.append(request) or httpx.Response(200, json={"errcode": 0})))
        assert not received and notice.attempts == 0 and notice.state == "pending"
        clock.advance(239)  # 最后心跳满默认300秒才投递，保留原成功与去重断言。
        assert send_one(
            db,
            app.state.settings,
            clock(),
            httpx.MockTransport(lambda request: httpx.Response(200, json={"errcode": 0})),
        )
    assert client.get("/api/notifications").json()["items"][0]["state"] == "sent"


@pytest.mark.parametrize(
    "state,operation,notify,expected",
    [
        ("succeeded", "run", False, 0),
        ("succeeded", "run", True, 1),
        ("succeeded", "check", True, 0),
        ("succeeded", "prepare", True, 0),
        ("cancelled", "run", True, 0),
        ("stopped", "run", True, 0),
        ("failed", "run", False, 1),
    ],
)
def test_notification_policy(
    client: TestClient,
    app: FastAPI,
    clock: Clock,
    state: str,
    operation: str,
    notify: bool,
    expected: int,
) -> None:
    from autojobs.persistence.operations import Run
    from autojobs.services.notifications import notify_run

    task, _ = setup_task(client)
    record = submit(client, task, operation)
    with app.state.database.sessions() as db:
        run = db.get(Run, record["id"])
        assert run
        run.state, run.snapshot = state, {**run.snapshot, "notify_success": notify}
        notify_run(db, run, clock())
        db.commit()
    response = client.get("/api/notifications").json()
    assert response["total"] == expected
    if expected:
        assert record["id"] in response["items"][0]["message"]
        assert (
            "任务完成 · 成功" in response["items"][0]["message"]
            if state == "succeeded"
            else "任务异常 · 失败" in response["items"][0]["message"]
        )
