"""真实PostgreSQL覆盖账号归属、MCP缩权及关联资源越权；不访问生产。"""

import json
import uuid
from typing import Any

from conftest import Clock, heartbeat_body, login
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select
from test_mcp_tokens import call, token
from test_platform import setup_task, submit

from autojobs.persistence.models import User
from autojobs.persistence.operations import Notification, Task
from autojobs.services.auth import create_admin


def member(app: FastAPI, clock: Clock, name: str = "member_one") -> str:
    from conftest import PASSWORD

    with app.state.database.sessions() as db:
        user = create_admin(db, name, PASSWORD, clock())
        user.role = "member"
        db.commit()
        return user.id


def create_task(client: TestClient, device_id: str, name: str = "本人任务") -> dict[str, Any]:
    response = client.post("/api/tasks", json={
        "name": name, "device_id": device_id, "python": "C:\\Python312\\python.exe",
        "queue_timeout_seconds": 120,
    })
    assert response.status_code == 201, response.text
    task = response.json()
    response = client.post(f"/api/tasks/{task['id']}/versions", params={"filename": "main.py"},
                          content=b"print('isolated-owner-test')",
                          headers={"Content-Type": "application/octet-stream"})
    assert response.status_code == 201
    return client.get(f"/api/tasks/{task['id']}").json()


def configuration(task: dict[str, Any]) -> dict[str, Any]:
    fields = ("name", "device_id", "python", "queue_timeout_seconds", "timeout_seconds",
              "stop_grace_seconds", "notify_success", "schedule_times", "schedule_mode",
              "schedule_cron", "schedule_enabled", "parameters")
    return {field: task[field] for field in fields}


def result(response: Any) -> dict[str, Any]:
    assert response.status_code == 200, response.text
    envelope = response.json()["result"]
    assert not envelope.get("isError"), response.text
    return envelope["structuredContent"]


def test_browser_member_owns_only_created_tasks_and_cannot_forge_creator(
    client: TestClient, app: FastAPI, clock: Clock,
) -> None:
    other, _ = setup_task(client)
    owner = member(app, clock)
    login(client, "member_one")
    own = create_task(client, other["device_id"])
    assert own["created_by"] == owner and own["created_by_username"] == "member_one"
    invalid = {**configuration(own), "created_by": other["created_by"]}
    assert client.post("/api/tasks", json=invalid).status_code == 422
    assert client.put(f"/api/tasks/{own['id']}", json=invalid).status_code == 422
    updated = client.put(f"/api/tasks/{own['id']}", json={
        **configuration(own), "name": "本人的已修改任务", "schedule_mode": "cron",
        "schedule_cron": "0 9 * * 1-5", "schedule_enabled": True,
    })
    assert updated.status_code == 200
    assert updated.json()["created_by"] == owner and updated.json()["next_scheduled_at"]
    for endpoint in ("/api/tasks", "/api/tasks?schedule=enabled", "/api/tasks?schedule=configured"):
        listed = client.get(endpoint).json()
        assert listed["total"] == 1 and listed["items"][0]["id"] == own["id"]
    assert client.get("/api/task-overview").json()["tasks_total"] == 1
    assert client.get("/api/task-overview").json()["schedules_enabled"] == 1
    assert client.get("/api/tasks?page=2&page_size=1").json()["items"] == []
    assert client.get(f"/api/tasks/{uuid.uuid4()}").status_code == 404


def test_member_cannot_read_or_mutate_other_task_versions_or_runs(
    client: TestClient, app: FastAPI, clock: Clock,
) -> None:
    other, _ = setup_task(client)
    run = submit(client, other)
    member(app, clock)
    login(client, "member_one")
    for path in (f"/api/tasks/{other['id']}", f"/api/tasks/{other['id']}/versions",
                 f"/api/runs/{run['id']}"):
        response = client.get(path)
        assert response.status_code == 404
        assert other["name"] not in response.text
    assert client.put(f"/api/tasks/{other['id']}", json=configuration(other)).status_code == 404
    assert client.request("DELETE", f"/api/tasks/{other['id']}", json={}).status_code == 404
    assert client.post(f"/api/tasks/{other['id']}/versions?filename=main.py",
                       content=b"print('cannot-upload')",
                       headers={"Content-Type": "application/octet-stream"}).status_code == 404
    for operation in ("runs", "environment/check", "environment/prepare"):
        response = client.post(f"/api/tasks/{other['id']}/{operation}", json={
            "request_id": str(uuid.uuid4())})
        assert response.status_code == 404
    for operation in ("stop", "cancel"):
        assert client.post(f"/api/runs/{run['id']}/{operation}", json={}).status_code == 404
    for path in ("/api/runs", f"/api/runs?task_id={other['id']}", "/api/runs?state=queued"):
        assert client.get(path).json()["total"] == 0
    assert client.get("/api/task-overview").json()["runs_queued"] == 0
    login(client)
    assert client.get(f"/api/runs/{run['id']}").json()["state"] == "queued"
    assert client.get(f"/api/tasks/{other['id']}").json()["current_version"] == other["current_version"]


def test_personal_token_of_admin_is_scoped_and_new_token_keeps_account_tasks(
    client: TestClient,
) -> None:
    own, _ = setup_task(client)
    owner = own["created_by"]
    personal = token(client, "operator")
    login(client, "admin_two")
    other = create_task(client, own["device_id"], "第二管理员任务")
    response = result(call(client, personal["token"], "autojobs_list_tasks"))
    assert response["total"] == 1 and response["items"][0]["id"] == own["id"]
    denied = call(client, personal["token"], "autojobs_get_task", {"task_id": other["id"]})
    assert denied.json()["result"]["isError"] and "TASK_NOT_FOUND" in denied.text
    for name, args in (
        ("autojobs_update_task", {"task_id": other["id"], "configuration": configuration(other)}),
        ("autojobs_run_task", {"task_id": other["id"], "request_id": str(uuid.uuid4())}),
        ("autojobs_delete_task", {"task_id": other["id"]}),
    ):
        assert call(client, personal["token"], name, args).json()["result"]["isError"]
    created = result(call(client, personal["token"], "autojobs_create_task", {
        "configuration": {"name": "令牌创建的本人任务", "device_id": own["device_id"],
                          "python": own["python"], "queue_timeout_seconds": 120}}))
    assert created["created_by"] == owner
    login(client)
    replacement = token(client, "operator")
    assert client.post(f"/api/mcp-tokens/{personal['record']['id']}/revoke", json={}).status_code == 200
    listed = result(call(client, replacement["token"], "autojobs_list_tasks"))
    assert {t["id"] for t in listed["items"]} == {own["id"], created["id"]}
    assert client.get(f"/api/tasks/{created['id']}").json()["created_by"] == owner


def test_readonly_scopes_and_platform_admin_access(client: TestClient) -> None:
    own, _ = setup_task(client)
    personal_read = token(client, "readonly")
    platform_read = token(client, "readonly", data_scope="platform")
    administrator = token(client, "admin")
    login(client, "admin_two")
    other = create_task(client, own["device_id"], "其他管理员任务")
    assert result(call(client, personal_read["token"], "autojobs_list_tasks"))["total"] == 1
    assert result(call(client, platform_read["token"], "autojobs_list_tasks"))["total"] == 2
    denied = call(client, platform_read["token"], "autojobs_update_task", {
        "task_id": other["id"], "configuration": configuration(other)})
    assert denied.json()["result"]["isError"] and "MCP_SCOPE_DENIED" in denied.text
    updated = result(call(client, administrator["token"], "autojobs_update_task", {
        "task_id": other["id"], "configuration": {**configuration(other), "name": "平台修改"}}))
    assert updated["name"] == "平台修改" and updated["created_by"] == other["created_by"]


def test_cross_account_request_key_conflicts_do_not_return_foreign_result(
    client: TestClient, app: FastAPI, clock: Clock,
) -> None:
    other, _ = setup_task(client)
    request_id = str(uuid.uuid4())
    foreign_run = submit(client, other, request_id=request_id)
    member(app, clock)
    login(client, "member_one")
    own = create_task(client, other["device_id"])
    response = client.post(f"/api/tasks/{own['id']}/runs", json={"request_id": request_id})
    assert response.status_code == 409
    assert foreign_run["id"] not in response.text and other["name"] not in response.text
    assert client.get("/api/runs").json()["items"] == []
    own_run = submit(client, own)
    assert client.post(f"/api/runs/{own_run['id']}/cancel", json={}).status_code == 200
    assert client.request("DELETE", f"/api/tasks/{own['id']}", json={}).status_code == 204
    assert client.get(f"/api/tasks/{own['id']}").status_code == 404
    assert client.get(f"/api/runs/{own_run['id']}").json()["state"] == "cancelled"
    assert client.get("/api/runs").json()["total"] == 1
    assert client.get("/api/tasks").json()["total"] == 0


def test_unattributed_legacy_task_visible_only_to_platform(
    client: TestClient, app: FastAPI,
) -> None:
    legacy, _ = setup_task(client)
    with app.state.database.sessions() as db:
        task = db.get(Task, legacy["id"])
        assert task is not None
        task.created_by = None
        db.commit()
    personal = token(client, "operator")
    assert result(call(client, personal["token"], "autojobs_list_tasks"))["items"] == []
    assert call(client, personal["token"], "autojobs_get_task", {"task_id": legacy["id"]}).json()["result"]["isError"]
    assert client.get(f"/api/tasks/{legacy['id']}").json()["created_by"] is None
    platform_list = client.get("/api/tasks").json()
    assert platform_list["total"] == 1 and platform_list["items"][0]["id"] == legacy["id"]
    assert platform_list["items"][0]["created_by_username"] is None


def test_notifications_and_shared_device_activity_do_not_leak_other_accounts(
    client: TestClient, app: FastAPI, clock: Clock,
) -> None:
    other, device_headers = setup_task(client)
    foreign_run = submit(client, other)
    member(app, clock)
    login(client, "member_one")
    own = create_task(client, other["device_id"])
    own_run = submit(client, own)
    with app.state.database.sessions() as db:
        for run_id, marker in ((foreign_run["id"], "foreign-secret-details"),
                               (own_run["id"], "own-details"), (None, "global-secret-details")):
            db.add(Notification(event_key=str(uuid.uuid4()), run_id=run_id, kind="isolated",
                                state="unconfigured", message=marker, created_at=clock(),
                                next_attempt_at=clock()))
        db.commit()
    notices = client.get("/api/notifications?page_size=1").json()
    assert notices["total"] == 1 and notices["items"][0]["message"] == "own-details"
    assert "foreign-secret" not in json.dumps(notices) and "global-secret" not in json.dumps(notices)
    assert client.get("/api/notifications?page_size=1&page=2").json()["items"] == []
    assert client.get("/api/notifications/channels").json() == {"items": []}
    for sequence, activity, visible in (
        (2, {"run_id": foreign_run["id"], "task_id": other["id"], "state": "running"}, False),
        (3, {"run_id": own_run["id"], "task_id": own["id"], "state": "running"}, True),
        (4, {"run_id": own_run["id"], "task_id": other["id"], "state": "running"}, False),
    ):
        assert client.post("/api/agent/heartbeat", headers=device_headers,
                           json=heartbeat_body(sequence, active=activity)).status_code == 200
        detail = client.get(f"/api/devices/{other['device_id']}").json()
        listed = client.get("/api/devices").json()["items"][0]
        for projection in (detail, listed):
            assert projection["availability"] == "busy"
            assert projection["last_active_run"] == (activity if visible else None)
    assert client.post("/api/devices/pairing-codes", json={"name": "blocked"}).status_code == 403
    assert client.post(f"/api/devices/{other['device_id']}/revoke", json={}).status_code == 403
    assert client.post(f"/api/notifications/channels/{uuid.uuid4()}/test", json={}).status_code == 403
    assert client.put(f"/api/notifications/channels/{uuid.uuid4()}", json={
        "name": "blocked", "enabled": True}).status_code == 403


def test_member_mcp_and_browser_share_owner_and_cannot_request_platform(
    client: TestClient, app: FastAPI, clock: Clock,
) -> None:
    other, _ = setup_task(client)
    owner = member(app, clock)
    login(client, "member_one")
    own = create_task(client, other["device_id"])
    personal = token(client, "operator")
    read = token(client, "readonly")
    for profile, data_scope in (("admin", "platform"), ("readonly", "platform"), ("operator", "platform")):
        denied = client.post("/api/mcp-tokens", json={
            "name": "forged-platform", "profile": profile, "data_scope": data_scope})
        assert denied.status_code in (403, 422)
    assert result(call(client, read["token"], "autojobs_list_tasks"))["items"][0]["id"] == own["id"]
    created = result(call(client, personal["token"], "autojobs_create_task", {
        "configuration": {"name": "成员MCP创建", "device_id": other["device_id"],
                          "python": own["python"], "queue_timeout_seconds": 120}}))
    assert created["created_by"] == owner
    assert client.get(f"/api/tasks/{created['id']}").status_code == 200
    with app.state.database.sessions() as db:
        stored = db.scalar(select(User).where(User.id == owner))
        assert stored is not None and stored.role == "member"
