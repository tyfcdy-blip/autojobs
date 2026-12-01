"""真实 PostgreSQL 验证环境绑定、版本快照和迟到报告；不运行业务脚本。"""

from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select
from test_platform import authorize, final_event, setup_task, submit
from test_task_parameters import configure, version_heartbeat

from autojobs.persistence.operations import Notification

MANAGED = r"C:\managed\Scripts\python.exe"


def prepared_task(client: TestClient) -> tuple[dict[str, Any], dict[str, str]]:
    task, headers = setup_task(client)
    version_heartbeat(client, headers, "0.4.0")
    prepare = submit(client, task, "prepare")
    authorize(client, headers, prepare)
    complete_prepare(client, headers, prepare)
    return client.get(f"/api/tasks/{task['id']}").json(), headers


def complete_prepare(client: TestClient, headers: dict[str, str], run: dict[str, Any]) -> None:
    event = final_event(run)
    event["detail"]["result"] = {"ready": True, "python": MANAGED, "checks": []}
    response = client.post(f"/api/agent/runs/{run['id']}/events", headers=headers, json=event)
    assert response.status_code == 200, response.text


def upload_changed_code(client: TestClient, task: dict[str, Any]) -> dict[str, Any]:
    response = client.post(
        f"/api/tasks/{task['id']}/versions?filename=main.py",
        content=b"print('version two')\n",
        headers={"Content-Type": "application/octet-stream"},
    )
    assert response.status_code == 201, response.text
    return client.get(f"/api/tasks/{task['id']}").json()


def test_environment_reuse_after_new_version_and_parameters(client: TestClient) -> None:
    task, headers = prepared_task(client)
    old_version = task["current_version"]["id"]
    task = upload_changed_code(client, task)
    assert task["current_version"]["id"] != old_version
    assert task["environment"]["prepared_python"] == MANAGED
    assert task["environment"]["stale"] is True
    task = configure(client, task, parameters=[{"name": "limit", "kind": "number", "value": 2}])
    assert task["environment"]["prepared_python"] == MANAGED
    check = submit(client, task, "check")
    command = client.get("/api/agent/commands", headers=headers).json()["command"]
    assert command["python"] == MANAGED
    assert command["version_id"] == task["current_version"]["id"]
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
    assert environment["stale"] is False and environment["prepared_python"] == MANAGED


def test_environment_reuse_invalidated_by_base_python_change(client: TestClient) -> None:
    task, headers = prepared_task(client)
    changed = configure(client, task, python=r"C:\Other\python.exe")
    assert changed["environment"] is None
    submit(client, changed, "check")
    assert (
        client.get("/api/agent/commands", headers=headers).json()["command"]["python"]
        == changed["python"]
    )


def test_environment_reuse_for_queued_check_after_prepare(client: TestClient) -> None:
    task, headers = setup_task(client)
    prepare = submit(client, task, "prepare")
    check = submit(client, task, "check")
    authorize(client, headers, prepare)
    complete_prepare(client, headers, prepare)
    command = client.get("/api/agent/commands", headers=headers).json()["command"]
    assert command["run_id"] == check["id"] and command["python"] == MANAGED
    assert client.get("/api/agent/commands", headers=headers).json()["command"] == command


def test_environment_reuse_late_old_prepare_preserves_binding_but_not_report(
    client: TestClient,
) -> None:
    task, headers = setup_task(client)
    prepare = submit(client, task, "prepare")
    authorize(client, headers, prepare)
    task = upload_changed_code(client, task)
    complete_prepare(client, headers, prepare)
    environment = client.get(f"/api/tasks/{task['id']}").json()["environment"]
    assert environment["prepared_python"] == MANAGED
    assert environment["stale"] is True and "report" not in environment


def test_environment_reuse_late_check_cannot_mark_new_parameters_ready(client: TestClient) -> None:
    task, headers = prepared_task(client)
    check = submit(client, task, "check")
    authorize(client, headers, check)
    task = configure(client, task, parameters=[{"name": "limit", "kind": "number", "value": 3}])
    event = final_event(check)
    event["detail"]["result"] = {"ready": True, "checks": []}
    assert (
        client.post(
            f"/api/agent/runs/{check['id']}/events", headers=headers, json=event
        ).status_code
        == 200
    )
    environment = client.get(f"/api/tasks/{task['id']}").json()["environment"]
    assert environment["prepared_python"] == MANAGED and environment["stale"] is True


def test_environment_reuse_late_prepare_cannot_restore_different_base_python(
    client: TestClient,
) -> None:
    task, headers = setup_task(client)
    prepare = submit(client, task, "prepare")
    authorize(client, headers, prepare)
    task = configure(client, task, python=r"C:\Other\python.exe")
    complete_prepare(client, headers, prepare)
    assert client.get(f"/api/tasks/{task['id']}").json()["environment"] is None


def test_environment_reuse_check_reconciling_is_silent(client: TestClient, app: FastAPI) -> None:
    task, headers = setup_task(client)
    check = submit(client, task, "check")
    authorize(client, headers, check)
    assert (
        client.post(
            f"/api/agent/runs/{check['id']}/events",
            headers=headers,
            json={"sequence": 1, "state": "reconciling", "detail": {}},
        ).status_code
        == 200
    )
    with app.state.database.sessions() as db:
        assert db.scalar(select(Notification).where(Notification.run_id == check["id"])) is None
