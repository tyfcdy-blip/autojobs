"""2.0.1通知策略：真实PG状态；钉钉网络由MockTransport隔离。"""

from concurrent.futures import ThreadPoolExecutor, TimeoutError
from threading import Event

import httpx
import pytest
from conftest import Clock, heartbeat_body, login
from cryptography.fernet import Fernet
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select
from test_platform import authorize, setup_task, submit

from autojobs.control import tick
from autojobs.persistence.models import AuditEvent, Device
from autojobs.persistence.operations import Notification, NotificationChannel, Run
from autojobs.services.notifications import delete_channel, notify_run, send_one


def robot(client: TestClient, app: FastAPI, **extra):
    app.state.settings.notification_key = SecretStr(Fernet.generate_key().decode())
    response = client.post("/api/notifications/channels", json={
        "name": "v201", "webhook": "https://oapi.dingtalk.com/robot/send?access_token=" + "a" * 64,
        **extra,
    })
    assert response.status_code == 201, response.text
    return response.json()


def deliver(app: FastAPI, clock: Clock, received: list, *, fail=False):
    def receiver(request):
        received.append(request)
        return httpx.Response(500 if fail else 200, json={"errcode": 1 if fail else 0})
    with app.state.database.sessions() as db:
        return send_one(db, app.state.settings, clock(), httpx.MockTransport(receiver))


def test_channel_default_legacy_and_update_preservation(client: TestClient, app: FastAPI):
    login(client)
    channel = robot(client, app)
    assert channel["offline_delay_seconds"] == 300
    identifier = channel["id"]
    with app.state.database.sessions() as db:
        from autojobs.services.notifications import cipher
        entry = db.get(NotificationChannel, identifier)
        entry.encrypted = cipher(app.state.settings).encrypt((
            '{"webhook":"https://oapi.dingtalk.com/robot/send?access_token=' + 'a'*64 + '","secret":""}'
        ).encode()).decode()
        db.commit()
    assert client.get("/api/notifications/channels").json()["items"][0]["offline_delay_seconds"] == 300
    for body, expected in [({"offline_delay_seconds": 600}, 600), ({}, 600)]:
        response = client.put(f"/api/notifications/channels/{identifier}", json={"name": "kept", **body})
        assert response.status_code == 200 and response.json()["offline_delay_seconds"] == expected
        assert "access_token" not in response.text


@pytest.mark.parametrize("value", [True, "300", 59, 86401, 300.5])
def test_delay_validation(client: TestClient, app: FastAPI, value):
    login(client)
    app.state.settings.notification_key = SecretStr(Fernet.generate_key().decode())
    assert client.post("/api/notifications/channels", json={"name":"v201", "offline_delay_seconds":value}).status_code == 422


def test_short_outage_reconnect_is_silent(client: TestClient, app: FastAPI, clock: Clock):
    task, headers = setup_task(client)
    robot(client, app)
    clock.advance(61)
    tick(app.state.database, app.state.settings, clock(), deliver=False)
    received = []
    assert deliver(app, clock, received) and not received
    assert client.get("/api/notifications").json()["items"][0]["attempts"] == 0
    assert client.post("/api/agent/heartbeat", headers=headers, json=heartbeat_body(2)).status_code == 200
    clock.advance(240)
    assert deliver(app, clock, received) and not received
    assert client.get("/api/notifications").json()["items"][0]["state"] == "suppressed"


def test_long_outage_boundary_and_retry_reconnect(client: TestClient, app: FastAPI, clock: Clock):
    _, headers = setup_task(client)
    robot(client, app, offline_delay_seconds=120)
    received = []
    clock.advance(61)
    tick(app.state.database, app.state.settings, clock(), deliver=False)
    assert deliver(app, clock, received) and not received
    clock.advance(58)
    assert not deliver(app, clock, received)
    clock.advance(1)
    assert deliver(app, clock, received, fail=True) and len(received) == 1
    assert client.post("/api/agent/heartbeat", headers=headers, json=heartbeat_body(2)).status_code == 200
    clock.advance(15)
    assert deliver(app, clock, received) and len(received) == 1
    assert client.get("/api/notifications").json()["items"][0]["state"] == "suppressed"


def test_long_outage_single_event_and_revocation(client: TestClient, app: FastAPI, clock: Clock):
    task, _ = setup_task(client)
    robot(client, app)
    clock.advance(300)
    tick(app.state.database, app.state.settings, clock(), deliver=False)
    tick(app.state.database, app.state.settings, clock(), deliver=False)
    received = []
    assert deliver(app, clock, received) and len(received) == 1
    assert not deliver(app, clock, received)
    assert client.get("/api/notifications").json()["total"] == 1
    with app.state.database.sessions() as db:
        device = db.get(Device, task["device_id"])
        device.last_seen_at = clock()
        db.commit()
    clock.advance(300)
    tick(app.state.database, app.state.settings, clock(), deliver=False)
    with app.state.database.sessions() as db:
        db.get(Device, task["device_id"]).revoked_at = clock()
        db.commit()
    assert deliver(app, clock, received) and len(received) == 1


def test_offline_run_reconciling_delayed_but_online_reconciling_immediate(client: TestClient, app: FastAPI, clock: Clock):
    task, headers = setup_task(client)
    robot(client, app)
    run = submit(client, task)
    authorize(client, headers, run)
    clock.advance(61)
    tick(app.state.database, app.state.settings, clock(), deliver=False)
    received = []
    while deliver(app, clock, received):
        pass
    assert not received
    notices = client.get("/api/notifications").json()["items"]
    assert len(notices) == 2 and all(n["attempts"] == 0 for n in notices)
    assert client.post("/api/agent/heartbeat", headers=headers, json=heartbeat_body(2)).status_code == 200
    clock.advance(240)
    while deliver(app, clock, received):
        pass
    assert not received
    with app.state.database.sessions() as db:
        record = db.get(Run, run["id"])
        notify_run(db, record, clock())  # 在线执行端报告的待核实事件，不冒充掉线。
        db.commit()
    assert deliver(app, clock, received) and len(received) == 1


def test_delete_preserves_history_and_permissions(client: TestClient, app: FastAPI, clock: Clock):
    login(client)
    channel = robot(client, app)
    path = f"/api/notifications/channels/{channel['id']}"
    client.post(path + "/test", json={})
    received = []
    deliver(app, clock, received)
    client.post(path + "/test", json={})
    csrf = client.headers.pop("X-CSRF-Token")
    assert client.request("DELETE", path, json={}).status_code == 403
    client.headers["X-CSRF-Token"] = csrf
    result = client.request("DELETE", path, json={})
    assert result.status_code == 200 and result.json() == {"id":channel["id"], "deleted": True}
    assert client.request("DELETE", path, json={}).status_code == 404
    assert client.get("/api/notifications/channels").json()["items"] == []
    history = client.get("/api/notifications").json()["items"]
    assert {n["state"] for n in history} == {"sent", "suppressed"}
    assert all(n["channel_id"] is None for n in history)
    assert not deliver(app, clock, received)
    with app.state.database.sessions() as db:
        assert db.scalar(select(AuditEvent).where(AuditEvent.action == "robot_deleted")) is not None


def test_delete_waits_for_inflight_delivery_without_losing_history(client: TestClient, app: FastAPI, clock: Clock):
    login(client)
    channel = robot(client, app)
    client.post(f"/api/notifications/channels/{channel['id']}/test", json={})
    sending, release, deleting = Event(), Event(), Event()
    with app.state.database.sessions() as db:
        from autojobs.persistence.models import User
        user = db.scalar(select(User).where(User.username == "admin_one"))
        db.expunge(user)
    def sender():
        def receiver(request):
            sending.set()
            assert release.wait(3)
            return httpx.Response(200, json={"errcode":0})
        with app.state.database.sessions() as db:
            return send_one(db, app.state.settings, clock(), httpx.MockTransport(receiver))
    def remover():
        deleting.set()
        with app.state.database.sessions() as db:
            delete_channel(db, channel["id"], user, clock())
    with ThreadPoolExecutor(2) as pool:
        sent = pool.submit(sender)
        assert sending.wait(3)
        removed = pool.submit(remover)
        assert deleting.wait(3)
        with pytest.raises(TimeoutError):
            removed.result(timeout=0.1)
        release.set()
        assert sent.result(timeout=4)
        removed.result(timeout=4)
    with app.state.database.sessions() as db:
        notice = db.scalar(select(Notification))
        assert notice.state == "sent" and notice.channel_id is None


@pytest.mark.parametrize("profile", ["readonly", "operator", "admin"])
def test_mcp_delete_scope(client: TestClient, app: FastAPI, profile):
    from test_mcp_tokens import call, token
    login(client)
    channel = robot(client, app)
    created = token(client, profile)
    response = call(client, created["token"], "autojobs_delete_notification_channel", {"channel_id":channel["id"]})
    if profile == "admin":
        assert response.status_code == 200
        assert response.json()["result"]["structuredContent"]["deleted"] is True
    else:
        assert response.status_code == 200
        assert response.json()["result"]["isError"] is True
        assert "SCOPE" in str(response.json())
        assert len(client.get("/api/notifications/channels").json()["items"]) == 1


def test_member_cannot_delete_channel(client: TestClient, app: FastAPI, clock: Clock):
    from test_account_task_access import member
    login(client)
    channel = robot(client, app)
    member(app, clock)
    login(client, "member_one")
    response = client.request("DELETE", f"/api/notifications/channels/{channel['id']}", json={})
    assert response.status_code == 403


def test_new_offline_epoch_supersedes_pending_and_does_not_send_old(client: TestClient, app: FastAPI, clock: Clock):
    _, headers = setup_task(client)
    robot(client, app)
    clock.advance(61)
    tick(app.state.database, app.state.settings, clock(), deliver=False)
    assert client.post("/api/agent/heartbeat", headers=headers, json=heartbeat_body(2)).status_code == 200
    clock.advance(300)
    tick(app.state.database, app.state.settings, clock(), deliver=False)
    received = []
    while deliver(app, clock, received):
        pass
    assert len(received) == 1
    notices = client.get("/api/notifications").json()["items"]
    assert {n["state"] for n in notices} == {"sent", "suppressed"}



def test_sender_shared_lock_does_not_block_new_notification_enqueue(client: TestClient, app: FastAPI, clock: Clock):
    from autojobs.services.notifications import enqueue_notification
    login(client)
    channel = robot(client, app)
    client.post(f"/api/notifications/channels/{channel['id']}/test", json={})
    sending, release = Event(), Event()
    def sender():
        def receiver(request):
            sending.set()
            assert release.wait(4)
            return httpx.Response(200, json={"errcode": 0})
        with app.state.database.sessions() as db:
            return send_one(db, app.state.settings, clock(), httpx.MockTransport(receiver))
    def enqueue():
        with app.state.database.sessions() as db:
            enqueue_notification(db, "v201-shared-lock", "failed", "合成错误", clock())
            db.commit()
    with ThreadPoolExecutor(2) as pool:
        sent = pool.submit(sender)
        assert sending.wait(3)
        try:
            queued = pool.submit(enqueue)
            queued.result(timeout=2)
            assert not sent.done()
        finally:
            release.set()
        assert sent.result(timeout=3)
    assert client.get("/api/notifications").json()["total"] == 2



def test_offline_run_final_result_suppresses_obsolete_reconciling_notice(client: TestClient, app: FastAPI, clock: Clock):
    task, headers = setup_task(client)
    robot(client, app)
    run = submit(client, task)
    authorize(client, headers, run)
    clock.advance(61)
    tick(app.state.database, app.state.settings, clock(), deliver=False)
    with app.state.database.sessions() as db:
        db.get(Run, run["id"]).state = "succeeded"
        db.commit()
    clock.advance(239)
    received = []
    while deliver(app, clock, received):
        pass
    assert len(received) == 1  # 电脑仍未心跳，设备离线有效；旧运行待核实提醒已失效。
    notices = client.get("/api/notifications").json()["items"]
    assert {n["kind"]:n["state"] for n in notices} == {"device_offline":"sent", "reconciling":"suppressed"}
