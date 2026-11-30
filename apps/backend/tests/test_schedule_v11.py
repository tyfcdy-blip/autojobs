"""真实 PostgreSQL Cron 保存、恢复、筛选和旧客户端兼容。"""

from typing import Any

from conftest import Clock
from fastapi import FastAPI
from fastapi.testclient import TestClient
from test_platform import setup_task

from autojobs.control import tick


def cron_body(task: dict[str, Any]) -> dict[str, Any]:
    return {
        key: task[key]
        for key in (
            "name",
            "device_id",
            "python",
            "queue_timeout_seconds",
            "timeout_seconds",
            "stop_grace_seconds",
            "notify_success",
            "parameters",
        )
    } | {
        "schedule_enabled": True,
        "schedule_times": [],
        "schedule_mode": "cron",
        "schedule_cron": "0 9 * * 1-5",
    }


def test_cron_persistence_filters_and_old_form_preservation(client: TestClient) -> None:
    task, _ = setup_task(client)
    body = cron_body(task)
    path = f"/api/tasks/{task['id']}"
    saved = client.put(path, json=body)
    assert saved.status_code == 200, saved.text
    assert saved.json()["next_scheduled_at"].startswith("2026-11-20T01:00:00")
    assert client.get("/api/tasks?schedule=configured").json()["total"] == 1
    assert client.get("/api/tasks?schedule=enabled").json()["total"] == 1
    assert client.get("/api/task-overview").json()["schedules_enabled"] == 1
    legacy = {
        key: value for key, value in body.items() if key not in ("schedule_mode", "schedule_cron")
    }
    legacy["schedule_enabled"] = False
    paused = client.put(path, json=legacy)
    assert paused.status_code == 200, paused.text
    assert paused.json()["schedule_cron"] == body["schedule_cron"]
    assert paused.json()["next_scheduled_at"] is None
    assert client.get("/api/tasks?schedule=paused").json()["total"] == 1
    assert client.get("/api/tasks?schedule=enabled").json()["total"] == 0


def test_cron_recovery_records_missed_and_keeps_current_window(
    client: TestClient,
    app: FastAPI,
    clock: Clock,
) -> None:
    task, _ = setup_task(client)
    body = cron_body(task) | {"schedule_cron": "* * * * *"}
    assert client.put(f"/api/tasks/{task['id']}", json=body).status_code == 200
    clock.advance(181)
    for _ in range(3):
        tick(app.state.database, app.state.settings, clock(), deliver=False)
    records = client.get("/api/runs").json()["items"]
    assert len(records) == 3
    assert sorted(run["state"] for run in records) == ["missed", "queued", "queued"]
    assert len({run["scheduled_for"] for run in records}) == 3
    tick(app.state.database, app.state.settings, clock(), deliver=False)
    assert client.get("/api/runs").json()["total"] == 3


def test_cron_invalid_mode_mix_and_impossible_date_do_not_save(client: TestClient) -> None:
    task, _ = setup_task(client)
    body = cron_body(task)
    path = f"/api/tasks/{task['id']}"
    for invalid in (
        body | {"schedule_times": ["09:00"]},
        body | {"schedule_cron": "0 0 31 2 *"},
        body | {"schedule_cron": ""},
        body | {"schedule_mode": "daily"},
    ):
        assert client.put(path, json=invalid).status_code == 422
    unchanged = client.get(path).json()
    assert unchanged["schedule_enabled"] is False
    assert unchanged["schedule_cron"] == ""
