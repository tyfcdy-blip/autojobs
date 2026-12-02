"""HTTP令牌真实PG验证；不访问真实外部系统。"""

from concurrent.futures import ThreadPoolExecutor, TimeoutError
from threading import Event
from uuid import uuid4

import pytest
from conftest import PASSWORD, Clock, login
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select
from test_account_task_access import create_task, member
from test_platform import setup_task

from autojobs.errors import ServiceError
from autojobs.persistence.api_tokens import ApiToken
from autojobs.persistence.models import AuditEvent, User
from autojobs.services import api_tokens


def issue(client: TestClient, tasks: list[str] | None = None, **extra):
    response = client.post("/api/api-tokens", json={"name": "synthetic-api", "allowed_task_ids": tasks or [], **extra})
    assert response.status_code == 201, response.text
    return response.json()


def test_create_edit_no_secret_rotation_or_expiry_extension(client: TestClient, app: FastAPI, clock: Clock):
    task, _ = setup_task(client)
    created = issue(client, [task["id"]], expires_in_days=7)
    raw, record = created["token"], created["record"]
    assert api_tokens.TOKEN_PATTERN.fullmatch(raw)
    assert record["prefix"] != raw and record["data_scope"] == "personal"
    clock.advance(60)
    response = client.put(f"/api/api-tokens/{record['id']}", json={
        "name": "edited", "allowed_task_ids": [], "scopes": ["runs:read"],
    })
    assert response.status_code == 200
    assert response.json()["expires_at"] == record["expires_at"]
    assert response.json()["allowed_task_ids"] == []
    assert raw not in response.text and raw not in client.get("/api/api-tokens").text
    with app.state.database.sessions() as db:
        saved, _ = api_tokens.authenticate(db, raw, clock(), "runs:read")
        assert saved.id == record["id"]
        db.commit()
    with app.state.database.sessions() as db, pytest.raises(ServiceError) as denied:
        api_tokens.authenticate(db, raw, clock(), "runs:execute")
    assert denied.value.code == "API_SCOPE_DENIED"
    changed = client.put(f"/api/api-tokens/{record['id']}", json={"name": "edited", "expires_in_days": 30})
    assert changed.status_code == 200 and changed.json()["expires_at"] > record["expires_at"]


@pytest.mark.parametrize("changes", [
    {"scopes": []}, {"scopes": ["runs:execute"]}, {"scopes": ["runs:read", "runs:read"]},
    {"scopes": ["admin"]}, {"expires_in_days": True}, {"expires_in_days": 0},
    {"expires_in_days": 366}, {"allowed_task_ids": [str(uuid4())]},
    {"allowed_task_ids": ["invalid"]}, {"created_by": "forged"}, {"data_scope": "all"},
])
def test_invalid_authorization_rejected(client: TestClient, changes):
    login(client)
    response = client.post("/api/api-tokens", json={"name": "synthetic-api", **changes})
    assert response.status_code == 422
    assert client.get("/api/api-tokens").json()["total"] == 0


def test_member_owner_upper_bound_and_other_token_denial(client: TestClient, app: FastAPI, clock: Clock):
    task, _ = setup_task(client)
    admin_token = issue(client, [task["id"]])
    identifier = member(app, clock)
    login(client, "member_one")
    for data in ({"data_scope": "platform"}, {"allowed_task_ids": [task["id"]]}):
        response = client.post("/api/api-tokens", json={"name": "blocked", **data})
        assert response.status_code in (403, 422)
    own = create_task(client, task["device_id"])
    own_token = issue(client, [own["id"]])
    assert client.get("/api/api-tokens").json()["total"] == 1
    assert client.put(f"/api/api-tokens/{admin_token['record']['id']}", json={"name": "blocked"}).status_code == 404
    login(client)
    # 管理员不能给普通成员的凭据提升到平台或授予别人的任务。
    for data in ({"data_scope": "platform"}, {"allowed_task_ids": [task["id"]]}):
        response = client.put(f"/api/api-tokens/{own_token['record']['id']}", json={"name": "blocked", **data})
        assert response.status_code in (403, 422)
    assert client.get("/api/api-tokens").json()["total"] == 2
    assert own_token["record"]["created_by"] == identifier


def test_deleted_or_duplicate_task_cannot_be_authorized(client: TestClient):
    task, _ = setup_task(client)
    response = client.post("/api/api-tokens", json={"name": "blocked", "allowed_task_ids": [task["id"], task["id"]]})
    assert response.status_code == 422
    assert client.request("DELETE", f"/api/tasks/{task['id']}", json={}).status_code == 204
    response = client.post("/api/api-tokens", json={"name": "blocked", "allowed_task_ids": [task["id"]]})
    assert response.status_code == 422


def test_csrf_revoke_expiry_and_rate_limit(client: TestClient, app: FastAPI, clock: Clock):
    login(client)
    created = issue(client)
    csrf = client.headers.pop("X-CSRF-Token")
    assert client.put(f"/api/api-tokens/{created['record']['id']}", json={"name": "no"}).status_code == 403
    client.headers["X-CSRF-Token"] = csrf
    for _ in range(2):
        with app.state.database.sessions() as db:
            api_tokens.authenticate(db, created["token"], clock(), "runs:read", rate_limit=2)
            db.commit()
    with app.state.database.sessions() as db, pytest.raises(ServiceError) as limited:
        api_tokens.authenticate(db, created["token"], clock(), "runs:read", rate_limit=2)
    assert limited.value.status == 429
    clock.advance(60)
    with app.state.database.sessions() as db:
        api_tokens.authenticate(db, created["token"], clock(), "runs:read", rate_limit=2)
        db.commit()
    revoked = client.post(f"/api/api-tokens/{created['record']['id']}/revoke", json={})
    assert revoked.status_code == 200
    assert client.post(f"/api/api-tokens/{created['record']['id']}/revoke", json={}).status_code == 200
    with app.state.database.sessions() as db, pytest.raises(ServiceError) as expired:
        api_tokens.authenticate(db, created["token"], clock(), "runs:read")
    assert expired.value.status == 401
    assert client.put(f"/api/api-tokens/{created['record']['id']}", json={"name": "no"}).status_code == 409
    fresh = issue(client, expires_in_days=1)
    clock.advance(86400)
    with app.state.database.sessions() as db, pytest.raises(ServiceError) as expired:
        api_tokens.authenticate(db, fresh["token"], clock(), "runs:read")
    assert expired.value.status == 401


@pytest.mark.parametrize("action", ["disable", "role", "password"])
def test_account_changes_revoke_api_credentials(client: TestClient, app: FastAPI, clock: Clock, action):
    login(client, "admin_two")
    created = issue(client)
    login(client)
    with app.state.database.sessions() as db:
        owner = db.scalar(select(User).where(User.username == "admin_two"))
        identifier = owner.id
    if action == "password":
        response = client.post(f"/api/accounts/{identifier}/reset-password", json={"password": PASSWORD + "-new"})
    else:
        response = client.put(f"/api/accounts/{identifier}", json={"role": "member" if action == "role" else "admin", "is_active": action != "disable"})
    assert response.status_code == 200
    with app.state.database.sessions() as db:
        assert db.get(ApiToken, created["record"]["id"]).revoked_at is not None
        with pytest.raises(ServiceError):
            api_tokens.authenticate(db, created["token"], clock(), "runs:read")


def test_token_edit_waits_for_authorized_transaction(client: TestClient, app: FastAPI, clock: Clock):
    login(client)
    created = issue(client)
    held, release = Event(), Event()
    def authorize():
        with app.state.database.sessions() as db:
            api_tokens.authenticate(db, created["token"], clock(), "runs:execute")
            held.set()
            assert release.wait(4)
            db.commit()
    def narrow():
        with app.state.database.sessions() as db:
            owner = db.scalar(select(User).where(User.username == "admin_one"))
            api_tokens.save(db, owner, "narrowed", ["runs:read"], [], "personal", None, clock(), created["record"]["id"])
    with ThreadPoolExecutor(2) as pool:
        running = pool.submit(authorize)
        assert held.wait(2)
        editing = pool.submit(narrow)
        try:
            with pytest.raises(TimeoutError):
                editing.result(.2)
        finally:
            release.set()
        running.result(3)
        editing.result(3)
    with app.state.database.sessions() as db, pytest.raises(ServiceError):
        api_tokens.authenticate(db, created["token"], clock(), "runs:execute")


def test_task_authorization_audit_keeps_diff_without_secret(client: TestClient, app: FastAPI):
    import json

    task, _ = setup_task(client)
    created = issue(client, [task["id"]])
    changed = client.put(f"/api/api-tokens/{created['record']['id']}", json={
        "name": "narrowed", "allowed_task_ids": [], "scopes": ["runs:read"],
    })
    assert changed.status_code == 200
    with app.state.database.sessions() as db:
        entries = db.scalars(select(AuditEvent).where(AuditEvent.target_id == created["record"]["id"])).all()
        event = next(e for e in entries if e.action == "api_token_updated")
        assert event.actor_id == created["record"]["created_by"]
        assert event.details["removed_task_ids"] == [task["id"]]
        assert event.details["added_task_ids"] == []
        assert event.details["before"]["scopes"] == ["runs:read", "runs:execute"]
        assert event.details["after"]["scopes"] == ["runs:read"]
        content = json.dumps(event.details)
        assert created["token"] not in content and "token_hash" not in content
