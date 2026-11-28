from concurrent.futures import ThreadPoolExecutor

from conftest import MACHINE, Clock, heartbeat_body, login, pair
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from autojobs.persistence.models import AuditEvent, Device, PairingCode
from autojobs.services.auth import digest


def test_pairing_hash_expiry_single_use_and_concurrent_consumption(
    client: TestClient, app: FastAPI, clock: Clock
) -> None:
    login(client)
    code = client.post("/api/devices/pairing-codes", json={"name": "  执行电脑  "}).json()
    assert code["device_name"] == "执行电脑"
    with app.state.database.sessions() as db:
        assert db.get(PairingCode, digest(code["code"])) is not None
        assert db.get(PairingCode, code["code"]) is None
    payload = {"pairing_code": code["code"], "machine": MACHINE}

    def register(_: int) -> tuple[int, dict]:
        with TestClient(app) as agent:
            response = agent.post("/api/agent/register", json=payload)
            return response.status_code, response.json()

    with ThreadPoolExecutor(max_workers=4) as executor:
        results = list(executor.map(register, range(4)))
    assert sorted(status for status, _ in results) == [201, 400, 400, 400]
    registration = next(body for status, body in results if status == 201)
    with app.state.database.sessions() as db:
        device = db.get(Device, registration["device_id"])
        assert device.token_hash == digest(registration["device_token"])
    expired = client.post("/api/devices/pairing-codes", json={"name": "expired"}).json()["code"]
    clock.advance(600)
    assert (
        client.post(
            "/api/agent/register", json={"pairing_code": expired, "machine": MACHINE}
        ).status_code
        == 400
    )


def test_heartbeat_replay_conflict_disconnect_and_activity_retention(
    client: TestClient, clock: Clock
) -> None:
    login(client)
    device = pair(client)
    path = "/api/devices/" + device["device_id"]
    headers = {"Authorization": "Bearer " + device["device_token"]}
    initial = client.get(path).json()
    assert (
        not initial["online"]
        and initial["availability"] == "unknown"
        and initial["last_seen_at"] is None
    )
    active = {"run_id": "run-1", "task_id": "task-1", "state": "running"}
    report = heartbeat_body(1, active=active)
    receipt = client.post("/api/agent/heartbeat", headers=headers, json=report)
    assert receipt.status_code == 200
    assert client.get(path).json()["availability"] == "busy"
    assert client.get("/api/overview").json()["devices_busy"] == 1
    clock.advance(60)
    replay = client.post("/api/agent/heartbeat", headers=headers, json=report)
    assert replay.json() == receipt.json()
    detail = client.get(path).json()
    assert (
        not detail["online"] and not detail["worker_online"] and detail["availability"] == "unknown"
    )
    assert detail["last_active_run"] == active
    assert (
        client.post("/api/agent/heartbeat", headers=headers, json=heartbeat_body(1)).status_code
        == 409
    )
    assert (
        client.post(
            "/api/agent/heartbeat", headers=headers, json=heartbeat_body(2, worker=False)
        ).status_code
        == 200
    )
    detail = client.get(path).json()
    assert (
        detail["online"]
        and detail["availability"] == "unknown"
        and detail["last_active_run"] == active
    )
    assert client.post("/api/agent/heartbeat", headers=headers, json=report).status_code == 409
    assert (
        client.post("/api/agent/heartbeat", headers=headers, json=heartbeat_body(3)).status_code
        == 200
    )
    detail = client.get(path).json()
    assert detail["availability"] == "idle" and detail["last_active_run"] is None
    identity = client.get("/api/agent/self", headers=headers).json()
    assert identity["last_sequence"] == 3 and identity["device_id"] == device["device_id"]


def test_revocation_is_immediate_idempotent_and_omitted_from_lists(
    client: TestClient, app: FastAPI
) -> None:
    login(client)
    device = pair(client)
    headers = {"Authorization": "Bearer " + device["device_token"]}
    assert (
        client.post("/api/agent/heartbeat", headers=headers, json=heartbeat_body(1)).status_code
        == 200
    )
    path = "/api/devices/" + device["device_id"]
    revoked = client.post(path + "/revoke", json={})
    assert revoked.status_code == 200 and not revoked.json()["online"]
    assert client.post(path + "/revoke", json={}).json() == revoked.json()
    assert (
        client.post("/api/agent/heartbeat", headers=headers, json=heartbeat_body(2)).status_code
        == 401
    )
    assert client.get("/api/agent/self", headers=headers).status_code == 401
    assert client.get(path).status_code == 200
    assert client.get("/api/devices").json()["total"] == 0
    assert client.get("/api/overview").json()["devices_total"] == 0
    with app.state.database.sessions() as db:
        assert (
            len(db.scalars(select(AuditEvent).where(AuditEvent.action == "device_revoked")).all())
            == 1
        )


def test_device_identity_no_arbitrary_targets_and_strict_protocol(client: TestClient) -> None:
    login(client)
    one, two = pair(client, "one"), pair(client, "two")
    headers = {"Authorization": "Bearer " + one["device_token"]}
    injected = {**heartbeat_body(1), "device_id": two["device_id"]}
    response = client.post("/api/agent/heartbeat", headers=headers, json=injected)
    assert response.status_code == 422 and two["device_id"] not in response.text
    for bad in (
        {"sequence": True},
        {"sequence": 0},
        {"sequence": 2**53},
        {"worker_online": "true"},
        {"machine": {**MACHINE, "hostname": "invalid\nname"}},
        {"protocol_version": "9"},
    ):
        assert (
            client.post(
                "/api/agent/heartbeat", headers=headers, json={**heartbeat_body(1), **bad}
            ).status_code
            == 422
        )
    assert (
        client.post("/api/agent/heartbeat", headers=headers, json=heartbeat_body(1)).status_code
        == 200
    )
    assert client.get("/api/devices/" + two["device_id"]).json()["last_sequence"] == 0
    assert client.get("/api/devices/not-a-uuid").status_code == 422
    assert client.get("/api/devices/00000000-0000-0000-0000-000000000000").status_code == 404


def test_pagination_validation_empty_and_reconciling_overview(client: TestClient) -> None:
    login(client)
    assert client.get("/api/devices").json()["items"] == []
    assert client.get("/api/overview").json() == {
        "devices_total": 0,
        "devices_online": 0,
        "devices_offline": 0,
        "devices_busy": 0,
        "devices_needs_attention": 0,
    }
    for query in ("page=0", "page_size=0", "page_size=101", "page=abc"):
        assert client.get("/api/devices?" + query).status_code == 422
    for name in ("", "   ", "x" * 81, "control\x00name"):
        assert client.post("/api/devices/pairing-codes", json={"name": name}).status_code == 422
    registrations = [pair(client, f"device-{index}") for index in range(3)]
    first = client.get("/api/devices?page=1&page_size=2").json()
    second = client.get("/api/devices?page=2&page_size=2").json()
    assert first["total"] == second["total"] == 3
    assert len(first["items"]) == 2 and len(second["items"]) == 1
    assert len({entry["id"] for entry in first["items"] + second["items"]}) == 3
    headers = {"Authorization": "Bearer " + registrations[0]["device_token"]}
    active = {"run_id": "run", "task_id": "task", "state": "reconciling"}
    client.post("/api/agent/heartbeat", headers=headers, json=heartbeat_body(1, active=active))
    assert client.get("/api/overview").json() == {
        "devices_total": 3,
        "devices_online": 1,
        "devices_offline": 2,
        "devices_busy": 0,
        "devices_needs_attention": 3,
    }
