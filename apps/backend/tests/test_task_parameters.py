"""参数快照、旧端兼容和定时分页；每例使用真实 PostgreSQL 隔离 schema。"""

import uuid
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from threading import Event, get_ident
from typing import Any

import pytest
from autojobs_protocol.parameters import TaskParameter
from conftest import Clock, heartbeat_body
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import event as sql_event
from test_platform import authorize, final_event, setup_task, submit

from autojobs.control import tick
from autojobs.persistence.operations import Run, Task
from autojobs.services.runs import enqueue
from autojobs.services.tasks import get_task

PARAMETERS = [
    {"name": "source", "kind": "input_file", "value": r"D:\业务 输入\订单.xlsx"},
    {"name": "limit", "kind": "number", "value": 12},
    {"name": "enabled", "kind": "boolean", "value": True},
]


def task_body(task: dict[str, Any], **changes: Any) -> dict[str, Any]:
    body = {
        key: task[key]
        for key in (
            "name",
            "device_id",
            "python",
            "queue_timeout_seconds",
            "schedule_times",
            "schedule_enabled",
        )
    }
    return {**body, **changes}


def version_heartbeat(
    client: TestClient, headers: dict[str, str], version: str, sequence: int = 2
) -> None:
    report = deepcopy(heartbeat_body(sequence))
    report["machine"]["agent_version"] = version
    response = client.post("/api/agent/heartbeat", headers=headers, json=report)
    assert response.status_code == 200, response.text


def configure(client: TestClient, task: dict[str, Any], **changes: Any) -> dict[str, Any]:
    response = client.put(f"/api/tasks/{task['id']}", json=task_body(task, **changes))
    assert response.status_code == 200, response.text
    return response.json()


def test_parameters_freeze_default_override_and_idempotency(client: TestClient) -> None:
    task, headers = setup_task(client)
    version_heartbeat(client, headers, "0.3.0")
    task = configure(client, task, parameters=PARAMETERS)
    request_id = str(uuid.uuid4())
    original = submit(client, task, request_id=request_id)
    assert original["parameters"] == PARAMETERS
    override = [{"name": "limit", "kind": "number", "value": 4}]
    override_request = {"request_id": str(uuid.uuid4()), "parameters": override}
    overridden = client.post(f"/api/tasks/{task['id']}/runs", json=override_request)
    assert overridden.status_code == 201, overridden.text
    assert overridden.json()["parameters"] == override
    assert client.get(f"/api/tasks/{task['id']}").json()["parameters"] == PARAMETERS
    configure(client, task, parameters=[])
    assert submit(client, task, request_id=request_id)["id"] == original["id"]
    repeated = client.post(f"/api/tasks/{task['id']}/runs", json=override_request)
    assert repeated.status_code == 201 and repeated.json()["id"] == overridden.json()["id"]
    changed = client.post(
        f"/api/tasks/{task['id']}/runs", json={**override_request, "parameters": []}
    )
    assert changed.status_code == 409 and changed.json()["error"]["code"] == "REQUEST_CONFLICT"
    command = client.get("/api/agent/commands", headers=headers).json()["command"]
    assert command["parameters"] == PARAMETERS
    assert client.get(f"/api/runs/{original['id']}").json()["parameters"] == PARAMETERS


def test_legacy_update_preserves_parameters_and_explicit_empty_clears(client: TestClient) -> None:
    task, headers = setup_task(client)
    version_heartbeat(client, headers, "0.3.0")
    task = configure(client, task, parameters=PARAMETERS)
    checking = submit(client, task, "check")
    authorize(client, headers, checking)
    event = final_event(checking)
    event["detail"]["result"] = {"ready": True, "checks": []}
    assert (
        client.post(
            f"/api/agent/runs/{checking['id']}/events", headers=headers, json=event
        ).status_code
        == 200
    )
    updated = configure(
        client, task, name="旧客户端修改定时", schedule_times=["09:00"], schedule_enabled=True
    )
    assert updated["parameters"] == PARAMETERS
    assert updated["environment"]["run_id"] == checking["id"]
    cleared = configure(client, updated, parameters=[])
    assert cleared["parameters"] == [] and cleared["environment"] is None


def test_snapshot_is_deep_copy(client: TestClient, app: FastAPI, clock: Clock) -> None:
    task, headers = setup_task(client)
    version_heartbeat(client, headers, "0.3.0")
    configure(client, task, parameters=PARAMETERS)
    with app.state.database.sessions() as db:
        saved_task = db.get(Task, task["id"])
        assert saved_task is not None
        supplied = [TaskParameter.model_validate(parameter) for parameter in PARAMETERS]
        run = enqueue(
            db,
            saved_task,
            str(uuid.uuid4()),
            "run",
            app.state.settings,
            clock(),
            parameters=supplied,
        )
        saved_task.configuration["parameters"][0]["value"] = r"D:\changed.xlsx"
        supplied[0].value = r"D:\also-changed.xlsx"
        assert run.snapshot["parameters"] == PARAMETERS
        assert run.snapshot["parameters_override"] == PARAMETERS
        db.rollback()


@pytest.mark.parametrize(
    "parameters",
    [
        [
            {"name": "duplicate", "kind": "string", "value": "a"},
            {"name": "duplicate", "kind": "string", "value": "b"},
        ],
        [{"name": "source", "kind": "input_file", "value": "relative.xlsx"}],
        [{"name": "flag", "kind": "boolean", "value": "true"}],
        [{"name": "number", "kind": "number", "value": True}],
        [{"name": "text", "kind": "string", "value": "x" * 2049}],
        [{"name": f"p{index}", "kind": "string", "value": "x"} for index in range(65)],
        [{"name": f"p{index}", "kind": "string", "value": "x" * 2048} for index in range(20)],
    ],
)
def test_parameter_validation_on_task_and_run(
    client: TestClient, parameters: list[dict[str, Any]]
) -> None:
    task, _ = setup_task(client)
    response = client.put(f"/api/tasks/{task['id']}", json=task_body(task, parameters=parameters))
    assert response.status_code == 422
    response = client.post(
        f"/api/tasks/{task['id']}/runs",
        json={"request_id": str(uuid.uuid4()), "parameters": parameters},
    )
    assert response.status_code == 422
    assert client.get("/api/runs").json()["total"] == 0


@pytest.mark.parametrize("operation", ["check", "prepare"])
def test_environment_rejects_run_overrides(client: TestClient, operation: str) -> None:
    task, _ = setup_task(client)
    response = client.post(
        f"/api/tasks/{task['id']}/environment/{operation}",
        json={"request_id": str(uuid.uuid4()), "parameters": []},
    )
    assert response.status_code == 422


def test_old_agent_can_run_no_parameters_but_rejects_parameters(client: TestClient) -> None:
    task, headers = setup_task(client)
    version_heartbeat(client, headers, "0.2.0")
    task = configure(client, task, parameters=PARAMETERS)
    for operation in ("runs", "environment/check", "environment/prepare"):
        response = client.post(
            f"/api/tasks/{task['id']}/{operation}", json={"request_id": str(uuid.uuid4())}
        )
        assert response.status_code == 409
        assert response.json()["error"]["code"] == "AGENT_UPGRADE_REQUIRED"
    response = client.post(
        f"/api/tasks/{task['id']}/runs", json={"request_id": str(uuid.uuid4()), "parameters": []}
    )
    assert response.status_code == 201, response.text
    assert response.json()["parameters"] == []
    command = client.get("/api/agent/commands", headers=headers).json()["command"]
    assert "parameters" not in command


def test_dispatch_rechecks_version_and_next_poll_continues(client: TestClient) -> None:
    task, headers = setup_task(client)
    version_heartbeat(client, headers, "0.3.0")
    task = configure(client, task, parameters=PARAMETERS)
    blocked = submit(client, task)
    configure(client, task, parameters=[])
    following = submit(client, task)
    version_heartbeat(client, headers, "0.2.0", sequence=3)
    assert client.get("/api/agent/commands", headers=headers).json() == {"command": None}
    blocked = client.get(f"/api/runs/{blocked['id']}").json()
    assert blocked["state"] == "failed" and blocked["error_code"] == "AGENT_UPGRADE_REQUIRED"
    command = client.get("/api/agent/commands", headers=headers).json()["command"]
    assert command["run_id"] == following["id"] and "parameters" not in command
    assert client.get("/api/notifications").json()["total"] == 1


def test_authorized_downgrade_does_not_release_active_run(client: TestClient) -> None:
    task, headers = setup_task(client)
    version_heartbeat(client, headers, "0.3.0")
    task = configure(client, task, parameters=PARAMETERS)
    running = submit(client, task)
    authorize(client, headers, running)
    version_heartbeat(client, headers, "0.2.0", sequence=3)
    assert client.get("/api/agent/commands", headers=headers).json() == {"command": None}
    assert client.get(f"/api/runs/{running['id']}").json()["state"] == "starting"


def test_old_json_records_read_empty_parameters(client: TestClient, app: FastAPI) -> None:
    task, headers = setup_task(client)
    run = submit(client, task)
    with app.state.database.sessions() as db:
        saved_task = db.get(Task, task["id"])
        saved_run = db.get(Run, run["id"])
        assert saved_task is not None and saved_run is not None
        saved_task.configuration = {
            key: value for key, value in saved_task.configuration.items() if key != "parameters"
        }
        saved_run.snapshot = {
            key: value
            for key, value in saved_run.snapshot.items()
            if key not in {"parameters", "parameters_override"}
        }
        db.commit()
    assert client.get(f"/api/tasks/{task['id']}").json()["parameters"] == []
    assert client.get(f"/api/runs/{run['id']}").json()["parameters"] == []
    assert "parameters" not in client.get("/api/agent/commands", headers=headers).json()["command"]


def test_schedule_old_agent_failure_does_not_stop_other_tasks(
    client: TestClient, app: FastAPI, clock: Clock
) -> None:
    first, headers = setup_task(client)
    second, second_headers = setup_task(client)
    version_heartbeat(client, headers, "0.2.0")
    version_heartbeat(client, second_headers, "0.3.0")
    for task in (first, second):
        configure(
            client, task, parameters=PARAMETERS, schedule_times=["08:01"], schedule_enabled=True
        )
    clock.advance(60)
    tick(app.state.database, app.state.settings, clock(), deliver=False)
    records = {run["task_id"]: run for run in client.get("/api/runs").json()["items"]}
    assert records[first["id"]]["state"] == "failed"
    assert records[first["id"]]["error_code"] == "AGENT_UPGRADE_REQUIRED"
    assert records[second["id"]]["state"] == "queued"
    assert all(run["parameters"] == PARAMETERS for run in records.values())
    assert client.get(f"/api/tasks/{first['id']}").json()["next_scheduled_at"] is not None
    tick(app.state.database, app.state.settings, clock(), deliver=False)
    assert client.get("/api/runs").json()["total"] == 2


def test_parameter_change_clears_environment_and_ignores_late_report(client: TestClient) -> None:
    task, headers = setup_task(client)
    version_heartbeat(client, headers, "0.3.0")
    task = configure(client, task, parameters=PARAMETERS)
    completed = submit(client, task, "check")
    authorize(client, headers, completed)
    event = final_event(completed)
    event["detail"]["result"] = {"ready": True, "checks": []}
    assert (
        client.post(
            f"/api/agent/runs/{completed['id']}/events", headers=headers, json=event
        ).status_code
        == 200
    )
    assert client.get(f"/api/tasks/{task['id']}").json()["environment"] is not None
    pending = submit(client, task, "check")
    authorize(client, headers, pending)
    assert configure(client, task, parameters=[])["environment"] is None
    late = final_event(pending)
    late["detail"]["result"] = {"ready": True, "checks": []}
    assert (
        client.post(
            f"/api/agent/runs/{pending['id']}/events", headers=headers, json=late
        ).status_code
        == 200
    )
    assert client.get(f"/api/tasks/{task['id']}").json()["environment"] is None
    assert client.get(f"/api/runs/{pending['id']}").json()["parameters"] == PARAMETERS


def test_environment_result_and_new_run_can_complete_concurrently(
    client: TestClient,
    app: FastAPI,
) -> None:
    task, headers = setup_task(client)
    version_heartbeat(client, headers, "0.3.0")
    task = configure(client, task, parameters=PARAMETERS)
    checking = submit(client, task, "check")
    authorize(client, headers, checking)
    event = final_event(checking)
    event["detail"]["result"] = {"ready": True, "checks": []}

    def report() -> int:
        with TestClient(app) as agent:
            return agent.post(
                f"/api/agent/runs/{checking['id']}/events", headers=headers, json=event
            ).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        reporting = pool.submit(report)
        new_run = pool.submit(submit, client, task)
        assert reporting.result(timeout=10) == 200
        assert new_run.result(timeout=10)["state"] == "queued"
    assert client.get(f"/api/tasks/{task['id']}").json()["environment"]["run_id"] == checking["id"]


@pytest.mark.parametrize("revoke_during_wait", [False, True])
def test_event_waiting_for_task_lock_preserves_lock_order_and_rechecks_identity(
    client: TestClient,
    app: FastAPI,
    clock: Clock,
    revoke_during_wait: bool,
) -> None:
    task, headers = setup_task(client)
    version_heartbeat(client, headers, "0.3.0")
    task = configure(client, task, parameters=PARAMETERS)
    checking = submit(client, task, "check")
    authorize(client, headers, checking)
    response_event = final_event(checking)
    response_event["detail"]["result"] = {"ready": True, "checks": []}
    task_lock_attempted = Event()
    main_thread = get_ident()
    engine = app.state.database.engine

    def observe_task_lock(
        connection: Any,
        cursor: Any,
        statement: str,
        parameters: Any,
        context: Any,
        executemany: bool,
    ) -> None:
        if get_ident() != main_thread and "FROM tasks" in statement and "FOR UPDATE" in statement:
            task_lock_attempted.set()

    def report() -> int:
        with TestClient(app) as agent:
            return agent.post(
                f"/api/agent/runs/{checking['id']}/events", headers=headers, json=response_event
            ).status_code

    sql_event.listen(engine, "before_cursor_execute", observe_task_lock)
    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            # 固定交错：A先锁任务；B完成首次鉴权后等待该任务；A再入队或撤销设备。
            with app.state.database.sessions() as db:
                saved_task = get_task(db, task["id"], lock=True)
                pending_report = pool.submit(report)
                assert task_lock_attempted.wait(timeout=5)
                if revoke_during_wait:
                    response = client.post(f"/api/devices/{task['device_id']}/revoke", json={})
                    assert response.status_code == 200, response.text
                else:
                    queued = enqueue(
                        db, saved_task, str(uuid.uuid4()), "run", app.state.settings, clock()
                    )
                    assert queued.state == "queued"
                db.commit()
            assert pending_report.result(timeout=10) == (401 if revoke_during_wait else 200)
    finally:
        sql_event.remove(engine, "before_cursor_execute", observe_task_lock)
    final = client.get(f"/api/runs/{checking['id']}").json()
    assert final["state"] == ("starting" if revoke_during_wait else "succeeded")
    environment = client.get(f"/api/tasks/{task['id']}").json()["environment"]
    assert (environment is None) if revoke_during_wait else environment["run_id"] == checking["id"]


def test_old_agent_overdue_schedule_remains_missed(
    client: TestClient,
    app: FastAPI,
    clock: Clock,
) -> None:
    task, headers = setup_task(client)
    version_heartbeat(client, headers, "0.2.0")
    configure(client, task, parameters=PARAMETERS, schedule_times=["08:01"], schedule_enabled=True)
    clock.advance(190)
    tick(app.state.database, app.state.settings, clock(), deliver=False)
    run = client.get("/api/runs").json()["items"][0]
    assert run["state"] == "missed" and run["error_code"] is None


def test_schedule_filters_before_count_and_pagination(client: TestClient, app: FastAPI) -> None:
    task, _ = setup_task(client)
    with app.state.database.sessions() as db:
        original = db.get(Task, task["id"])
        assert original is not None
        for index in range(25):
            configuration = deepcopy(original.configuration)
            configuration.update(schedule_times=["09:00"], schedule_enabled=index % 2 == 0)
            db.add(
                Task(
                    name=f"分页任务-{index}",
                    device_id=original.device_id,
                    configuration=configuration,
                    created_at=original.created_at,
                    updated_at=original.updated_at,
                )
            )
        db.commit()
    expected = {"all": 26, "configured": 25, "enabled": 13, "paused": 12}
    for schedule, total in expected.items():
        response = client.get(
            "/api/tasks", params={"schedule": schedule, "page": 2, "page_size": 10}
        )
        assert response.status_code == 200, response.text
        page = response.json()
        assert page["total"] == total and len(page["items"]) == min(10, total - 10)
        if schedule != "all":
            assert all(task["schedule_times"] for task in page["items"])
        if schedule in {"enabled", "paused"}:
            assert all(
                task["schedule_enabled"] == (schedule == "enabled") for task in page["items"]
            )
    assert client.get("/api/tasks?schedule=invalid").status_code == 422
    assert client.get("/api/tasks?schedule=paused&page=3&page_size=10").json()["items"] == []
