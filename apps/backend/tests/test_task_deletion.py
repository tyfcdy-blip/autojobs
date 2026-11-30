"""删除保留历史，拒绝在途任务；真实PostgreSQL验证锁和鉴权。"""

from concurrent.futures import ThreadPoolExecutor

import pytest
from conftest import Clock
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from test_platform import setup_task, submit

from autojobs.control import tick
from autojobs.persistence.models import AuditEvent
from autojobs.persistence.operations import Run, Task, TaskVersion


@pytest.fixture(autouse=True)
def json_write_header(client: TestClient) -> None:
    # 与网页DELETE一致，写入口沿用现有JSON Content-Type边界。
    client.headers["Content-Type"] = "application/json"


@pytest.mark.parametrize("state", ["queued", "starting", "running", "stopping", "reconciling"])
def test_delete_rejects_pending_runs(client: TestClient, app: FastAPI, state: str) -> None:
    task, _ = setup_task(client)
    run = submit(client, task)
    with app.state.database.sessions() as db:
        record = db.get(Run, run["id"])
        assert record
        record.state = state
        db.commit()
    response = client.delete(f"/api/tasks/{task['id']}")
    assert response.status_code == 409
    assert response.json()["error"]["code"] == "TASK_HAS_ACTIVE_RUNS"
    assert client.get(f"/api/tasks/{task['id']}").status_code == 200


def test_delete_keeps_history_hides_task_and_blocks_new_work(
    client: TestClient, app: FastAPI, clock: Clock
) -> None:
    task, _ = setup_task(client)
    run = submit(client, task)
    with app.state.database.sessions() as db:
        record = db.get(Run, run["id"])
        assert record
        record.state = "failed"
        task_record = db.get(Task, task["id"])
        assert task_record
        task_record.configuration = {
            **task_record.configuration,
            "schedule_enabled": True,
            "schedule_times": ["08:01"],
        }
        task_record.next_scheduled_at = clock()
        db.commit()
    assert client.delete(f"/api/tasks/{task['id']}").status_code == 204
    assert client.delete(f"/api/tasks/{task['id']}").status_code == 204
    assert client.get("/api/tasks").json()["total"] == 0
    assert client.get("/api/tasks?schedule=configured").json()["total"] == 0
    assert client.get(f"/api/tasks/{task['id']}").status_code == 404
    assert client.get(f"/api/runs/{run['id']}").status_code == 200
    assert (
        client.post(
            f"/api/tasks/{task['id']}/runs",
            json={"request_id": "00000000-0000-4000-8000-000000000001"},
        ).status_code
        == 404
    )
    assert (
        client.post(
            f"/api/tasks/{task['id']}/versions?filename=x.py",
            content=b"pass",
            headers={"Content-Type": "application/octet-stream"},
        ).status_code
        == 404
    )
    tick(app.state.database, app.state.settings, clock(), deliver=False)
    with app.state.database.sessions() as db:
        assert (
            db.scalar(select(func.count(TaskVersion.id)).where(TaskVersion.task_id == task["id"]))
            == 1
        )
        assert db.scalar(select(func.count(Run.id)).where(Run.task_id == task["id"])) == 1
        assert (
            db.scalar(select(func.count(AuditEvent.id)).where(AuditEvent.action == "task_deleted"))
            == 1
        )


def test_delete_requires_authentication_and_csrf(client: TestClient) -> None:
    task, _ = setup_task(client)
    endpoint = f"/api/tasks/{task['id']}"
    saved = client.headers.pop("X-CSRF-Token")
    assert client.delete(endpoint).status_code == 403
    client.headers["X-CSRF-Token"] = saved
    client.cookies.clear()
    assert client.delete(endpoint).status_code == 401


def test_repeated_concurrent_delete_is_idempotent(client: TestClient, app: FastAPI) -> None:
    task, _ = setup_task(client)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(
            pool.map(lambda _: client.delete(f"/api/tasks/{task['id']}").status_code, range(2))
        )
    assert results == [204, 204]
    with app.state.database.sessions() as db:
        assert (
            db.scalar(select(func.count(AuditEvent.id)).where(AuditEvent.action == "task_deleted"))
            == 1
        )
