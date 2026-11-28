"""真实并发、升级保留数据与分页查询规模。"""

from concurrent.futures import ThreadPoolExecutor
from typing import Any

from alembic import command
from conftest import ORIGIN, Clock, heartbeat_body
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import event, select
from test_platform import authorize, final_event, setup_task, submit

from autojobs.api.operation_models import TaskInput
from autojobs.migration import migration_config, upgrade
from autojobs.persistence.models import Device, User
from autojobs.persistence.operations import Task
from autojobs.services.tasks import save_task


def test_cancel_authorization_race_has_single_decision(client: TestClient, app: FastAPI) -> None:
    task, headers = setup_task(client)
    run = submit(client, task)
    client.get("/api/agent/commands", headers=headers)
    csrf = client.headers["X-CSRF-Token"]

    def cancellation() -> tuple[int, dict[str, Any]]:
        with TestClient(
            app,
            base_url="http://127.0.0.1",
            cookies=client.cookies,
            headers={"Origin": ORIGIN, "X-CSRF-Token": csrf},
        ) as browser:
            response = browser.post(f"/api/runs/{run['id']}/cancel", json={})
            return response.status_code, response.json()

    def authorization() -> tuple[int, dict[str, Any]]:
        with TestClient(app, headers=headers) as agent:
            response = agent.post(f"/api/agent/runs/{run['id']}/authorize", json={})
            return response.status_code, response.json()

    with ThreadPoolExecutor(max_workers=2) as pool:
        cancel_future, authorize_future = pool.submit(cancellation), pool.submit(authorization)
        cancelled, authorized = cancel_future.result(), authorize_future.result()
    assert authorized[0] == 200
    if cancelled[0] == 200:
        assert cancelled[1]["state"] == "cancelled" and not authorized[1]["authorized"]
    else:
        assert cancelled[0] == 409 and authorized[1]["authorized"]


def test_newer_heartbeat_cannot_release_unfinished_run(client: TestClient) -> None:
    task, headers = setup_task(client)
    first, second = submit(client, task), submit(client, task)
    authorize(client, headers, first)
    client.post("/api/agent/heartbeat", headers=headers, json=heartbeat_body(2))
    assert (
        client.get("/api/agent/commands", headers=headers).json()["command"]["run_id"]
        == first["id"]
    )
    assert client.get(f"/api/runs/{second['id']}").json()["state"] == "queued"


def test_old_environment_completion_cannot_replace_edited_python(client: TestClient) -> None:
    task, headers = setup_task(client)
    run = submit(client, task, "prepare")
    authorize(client, headers, run)
    body = {key: task[key] for key in ("name", "device_id", "python", "queue_timeout_seconds")}
    body["python"] = "D:\\Other\\python.exe"
    client.put(f"/api/tasks/{task['id']}", json=body)
    event_body = final_event(run)
    event_body["detail"]["result"] = {"ready": True, "python": "C:\\old\\python.exe"}
    assert (
        client.post(
            f"/api/agent/runs/{run['id']}/events", headers=headers, json=event_body
        ).status_code
        == 200
    )
    assert client.get(f"/api/tasks/{task['id']}").json()["environment"] is None


def test_upgrade_preserves_m1a_accounts_and_devices(client: TestClient, app: FastAPI) -> None:
    task, _ = setup_task(client)
    config = app.state.settings
    with app.state.database.sessions() as db:
        before = [(user.id, user.password_hash) for user in db.scalars(select(User))]
        device_before = [(device.id, device.token_hash) for device in db.scalars(select(Device))]
    command.downgrade(migration_config(config), "0001_device_monitoring")
    upgrade(config)
    with app.state.database.sessions() as db:
        assert before == [(user.id, user.password_hash) for user in db.scalars(select(User))]
        assert device_before == [
            (device.id, device.token_hash) for device in db.scalars(select(Device))
        ]
        assert db.scalar(select(Task)) is None
    assert client.get("/api/auth/session").status_code == 200


def test_task_page_queries_are_bounded(client: TestClient, app: FastAPI, clock: Clock) -> None:
    task, _ = setup_task(client)
    with app.state.database.sessions() as db:
        user = db.scalar(select(User))
        assert user
        for index in range(30):
            save_task(
                db,
                TaskInput(
                    name=f"测试任务{index}",
                    device_id=task["device_id"],
                    python=task["python"],
                    queue_timeout_seconds=120,
                ),
                user,
                clock(),
            )
    statements: list[str] = []

    def count(
        connection: Any, cursor: Any, statement: str, parameters: Any, context: Any, many: bool
    ) -> None:
        statements.append(statement)

    event.listen(app.state.database.engine, "before_cursor_execute", count)
    try:
        response = client.get("/api/tasks?page_size=20")
        assert response.status_code == 200 and len(response.json()["items"]) == 20
        assert response.json()["total"] == 31
        assert len(statements) <= 5
        assert "package" not in response.text
    finally:
        event.remove(app.state.database.engine, "before_cursor_execute", count)


def test_notification_network_cannot_block_schedule_scan(
    client: TestClient, app: FastAPI, clock: Clock, monkeypatch: Any
) -> None:
    from autojobs.control import tick

    task, _ = setup_task(client)
    run = submit(client, task)

    def unexpected_network(*args: Any) -> bool:
        raise AssertionError("计划扫描不能同步调用通知网络")

    monkeypatch.setattr("autojobs.control.send_one", unexpected_network)
    clock.advance(121)
    tick(app.state.database, app.state.settings, clock(), deliver=False)
    assert client.get(f"/api/runs/{run['id']}").json()["state"] == "queue_expired"


def test_reconciling_event_alerts_once_without_waiting_offline(client: TestClient) -> None:
    task, headers = setup_task(client)
    run = submit(client, task)
    authorize(client, headers, run)
    body = {"sequence": 4, "state": "reconciling", "detail": {"message": "worker重启，等待核实"}}
    endpoint = f"/api/agent/runs/{run['id']}/events"
    assert client.post(endpoint, headers=headers, json=body).status_code == 200
    assert client.post(endpoint, headers=headers, json=body).status_code == 200
    notices = client.get("/api/notifications").json()["items"]
    assert len(notices) == 1 and notices[0]["kind"] == "reconciling"
