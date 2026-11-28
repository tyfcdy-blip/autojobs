from concurrent.futures import ThreadPoolExecutor

from conftest import ORIGIN, heartbeat_body, login, pair
from fastapi import FastAPI
from fastapi.testclient import TestClient


def test_duplicate_concurrent_heartbeats_return_identical_receipt(
    client: TestClient, app: FastAPI
) -> None:
    login(client)
    device = pair(client)
    headers = {"Authorization": "Bearer " + device["device_token"]}

    def send(_: int) -> dict:
        with TestClient(app) as agent:
            response = agent.post("/api/agent/heartbeat", json=heartbeat_body(1), headers=headers)
            assert response.status_code == 200
            return response.json()

    with ThreadPoolExecutor(max_workers=4) as executor:
        receipts = list(executor.map(send, range(4)))
    assert all(receipt == receipts[0] for receipt in receipts)
    assert client.get("/api/devices/" + device["device_id"]).json()["last_sequence"] == 1


def test_competing_same_sequence_cannot_both_change_state(client: TestClient, app: FastAPI) -> None:
    login(client)
    device = pair(client)
    headers = {"Authorization": "Bearer " + device["device_token"]}

    def send(worker: bool) -> int:
        with TestClient(app) as agent:
            return agent.post(
                "/api/agent/heartbeat", json=heartbeat_body(1, worker=worker), headers=headers
            ).status_code

    with ThreadPoolExecutor(max_workers=2) as executor:
        statuses = list(executor.map(send, [True, False]))
    assert sorted(statuses) == [200, 409]


def test_revocation_racing_heartbeat_leaves_device_unauthorized(
    client: TestClient, app: FastAPI
) -> None:
    login(client)
    device = pair(client)
    headers = {"Authorization": "Bearer " + device["device_token"]}

    def send() -> int:
        with TestClient(app) as agent:
            return agent.post(
                "/api/agent/heartbeat", json=heartbeat_body(1), headers=headers
            ).status_code

    def revoke() -> int:
        with TestClient(
            app,
            base_url="http://127.0.0.1",
            cookies=client.cookies,
            headers={"Origin": ORIGIN, "X-CSRF-Token": client.headers["X-CSRF-Token"]},
        ) as admin:
            return admin.post(
                "/api/devices/" + device["device_id"] + "/revoke", json={}
            ).status_code

    with ThreadPoolExecutor(max_workers=2) as executor:
        heartbeat_future = executor.submit(send)
        revocation_future = executor.submit(revoke)
        assert heartbeat_future.result() in {200, 401}
        assert revocation_future.result() == 200
    assert client.get("/api/agent/self", headers=headers).status_code == 401
    assert (
        client.post("/api/agent/heartbeat", headers=headers, json=heartbeat_body(2)).status_code
        == 401
    )
    assert not client.get("/api/devices/" + device["device_id"]).json()["online"]
