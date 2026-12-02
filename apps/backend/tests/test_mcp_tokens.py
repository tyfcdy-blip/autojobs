"""真实 PostgreSQL 验证令牌、撤销、权限及旧浏览器边界；不访问外部服务。"""

import json
import uuid
from concurrent.futures import ThreadPoolExecutor, TimeoutError
from threading import Event, get_ident
from typing import Any

import pytest
from conftest import Clock, login, pair
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import event as sql_event
from sqlalchemy import select

from autojobs.errors import ServiceError
from autojobs.persistence.mcp_tokens import McpToken
from autojobs.persistence.models import AuditEvent
from autojobs.services import mcp_tokens
from autojobs.services.auth import digest


def token(client: TestClient, profile: str = "operator", **kwargs: Any) -> dict[str, Any]:
    response = client.post("/api/mcp-tokens", json={"name": "isolated-mcp", "profile": profile,
                                                  **kwargs})
    assert response.status_code == 201, response.text
    return response.json()


def call(client: TestClient, secret: str, name: str, arguments: dict[str, Any] | None = None,
         **headers: str) -> Any:
    return client.post("/api/mcp/", headers={
        "Authorization": "Bearer " + secret, "Host": "127.0.0.1:5173",
        "Accept": "application/json, text/event-stream", "MCP-Protocol-Version": "2025-03-26",
        **headers,
    }, json={"jsonrpc": "2.0", "id": 1, "method": "tools/call",
             "params": {"name": name, "arguments": arguments or {}}})


def test_create_list_revoke_and_secret_storage(client: TestClient, app: FastAPI) -> None:
    login(client)
    created = token(client)
    secret, record = created["token"], created["record"]
    assert secret.startswith("ajm_") and len(secret) == 47
    assert record["profile"] == "operator" and record["scopes"] == [
        "read", "tasks:write", "runs:execute"]
    listed = client.get("/api/mcp-tokens").json()
    assert listed["total"] == 1 and listed["items"][0] == record
    assert secret not in json.dumps(listed) and digest(secret) not in json.dumps(listed)
    with app.state.database.sessions() as db:
        stored = db.get(McpToken, record["id"])
        assert stored.token_hash == digest(secret) and secret not in repr(stored.__dict__)
    revoked = client.post(f"/api/mcp-tokens/{record['id']}/revoke", json={})
    assert revoked.status_code == 200 and revoked.json()["revoked_at"]
    again = client.post(f"/api/mcp-tokens/{record['id']}/revoke", json={})
    assert again.json() == revoked.json()
    with app.state.database.sessions() as db:
        events = db.scalars(select(AuditEvent).where(AuditEvent.target_id == record["id"])).all()
        assert sorted(event.action for event in events) == ["mcp_token_created", "mcp_token_revoked"]


@pytest.mark.parametrize("change", [
    {"name": ""}, {"name": "\x00secret"}, {"name": "a" * 81},
    {"profile": "root"}, {"expires_in_days": 0}, {"expires_in_days": 366},
    {"expires_in_days": True}, {"expires_in_days": "90"}, {"scopes": ["admin"]},
])
def test_create_validation(client: TestClient, change: dict[str, Any]) -> None:
    login(client)
    response = client.post("/api/mcp-tokens", json={"name": "isolated", **change})
    assert response.status_code == 422
    assert "input" not in response.text and "\x00secret" not in response.text


def test_token_never_replaces_cookie_or_csrf(client: TestClient) -> None:
    login(client)
    secret = token(client, "admin")["token"]
    client.cookies.clear()
    client.headers.pop("X-CSRF-Token", None)
    headers = {"Authorization": "Bearer " + secret, "X-Autojobs-Mcp-Principal": "admin"}
    assert client.get("/api/tasks", headers=headers).status_code == 401
    assert client.get("/api/mcp-tokens", headers=headers).status_code == 401
    assert client.post("/api/mcp-tokens", json={"name": "forged"}, headers=headers).status_code == 401
    login(client)
    client.headers.pop("X-CSRF-Token", None)
    assert client.post("/api/mcp-tokens", json={"name": "forged"}, headers=headers).status_code == 403


def test_readonly_session_and_scope_denial(client: TestClient) -> None:
    login(client)
    created = token(client, "readonly")
    session = call(client, created["token"], "autojobs_session")
    assert session.status_code == 200 and session.json()["result"]["isError"] is False
    assert "readonly" in session.text and "admin_one" in session.text
    assert "csrf" not in session.text and created["token"] not in session.text
    assert call(client, created["token"], "autojobs_overview").json()["result"]["isError"] is False
    denied = call(client, created["token"], "autojobs_create_pairing_code", {"name": "blocked"})
    assert denied.status_code == 200 and denied.json()["result"]["isError"] is True
    assert "MCP_SCOPE_DENIED" in denied.text
    listed = client.get("/api/mcp-tokens").json()["items"][0]
    assert listed["last_used_at"] is not None


def test_expiry_and_revocation_apply_on_next_request(client: TestClient, clock: Clock) -> None:
    login(client)
    created = token(client, "readonly", expires_in_days=1)
    assert call(client, created["token"], "autojobs_list_devices").status_code == 200
    client.post(f"/api/mcp-tokens/{created['record']['id']}/revoke", json={})
    assert call(client, created["token"], "autojobs_list_devices").status_code == 401
    expiring = token(client, "readonly", expires_in_days=1)
    clock.advance(86400)
    assert call(client, expiring["token"], "autojobs_list_devices").status_code == 401


def test_device_token_and_bad_origin_host_rejected(client: TestClient) -> None:
    login(client)
    device = pair(client)
    assert call(client, device["device_token"], "autojobs_list_devices").status_code == 401
    created = token(client)
    assert call(client, created["token"], "autojobs_list_devices", Origin="https://evil.invalid").status_code == 403
    assert call(client, created["token"], "autojobs_list_devices", Host="evil.invalid").status_code == 421
    client.headers.pop("Origin", None)
    assert call(client, created["token"], "autojobs_list_devices").status_code == 200


def test_operator_tasks_admin_devices(client: TestClient) -> None:
    login(client)
    device = pair(client)
    operator = token(client)
    configuration = {"name": "MCP隔离任务", "device_id": device["device_id"],
                     "python": "C:\\Python312\\python.exe", "queue_timeout_seconds": 120}
    response = call(client, operator["token"], "autojobs_create_task", {"configuration": configuration})
    assert response.status_code == 200 and response.json()["result"]["isError"] is False
    assert client.get("/api/tasks").json()["total"] == 1
    forbidden = call(client, operator["token"], "autojobs_create_pairing_code", {"name": "blocked"})
    assert "MCP_SCOPE_DENIED" in forbidden.text
    administrator = token(client, "admin")
    allowed = call(client, administrator["token"], "autojobs_create_pairing_code", {"name": "allowed"})
    assert allowed.json()["result"]["isError"] is False


def test_unknown_and_pagination(client: TestClient) -> None:
    login(client)
    assert client.get("/api/mcp-tokens?page_size=101").status_code == 422
    assert client.get("/api/mcp-tokens?page=0").status_code == 422
    assert client.post(f"/api/mcp-tokens/{uuid.uuid4()}/revoke", json={}).status_code == 404
    assert client.get("/api/mcp-tokens").json()["items"] == []
    for index in range(3):
        token(client, name=f"isolated-{index}")
    response = client.get("/api/mcp-tokens?page=2&page_size=2").json()
    assert response["total"] == 3 and len(response["items"]) == 1


@pytest.mark.parametrize("method,path", [
    ("GET", "/auth/session"), ("POST", "/auth/login"), ("GET", "/mcp-tokens"),
    ("POST", "/mcp-tokens"), ("GET", "/agent/commands"), ("POST", "/agent/register"),
    ("POST", "/tasks/../mcp-tokens"), ("GET", "https://evil.invalid/tasks"),
    ("GET", "/accounts"), ("POST", "/accounts"),
    ("GET", "/tasks?other=1"), ("PATCH", "/tasks"),
])
def test_bridge_scope_whitelist_denies_unexposed_routes(method: str, path: str) -> None:
    with pytest.raises(ServiceError) as failure:
        mcp_tokens.required_scope(method, path)
    assert failure.value.code == "MCP_SCOPE_DENIED"


def test_internal_principal_rechecks_database(client: TestClient, app: FastAPI, clock: Clock) -> None:
    login(client)
    created = token(client, "readonly")
    record = created["record"]
    principal = mcp_tokens.McpPrincipal(record["id"], digest(created["token"]), record["created_by"])
    with app.state.database.sessions() as db:
        assert mcp_tokens.authenticate(db, principal, clock(), "read")[0].id == record["id"]
        with pytest.raises(ServiceError) as failure:
            mcp_tokens.authenticate(db, principal, clock(), "tasks:write")
        assert failure.value.status == 403
    with app.state.database.sessions() as db:
        forged = mcp_tokens.McpPrincipal(record["id"], "0" * 64, record["created_by"])
        with pytest.raises(ServiceError) as failure:
            mcp_tokens.authenticate(db, forged, clock(), "read")
        assert failure.value.status == 401
    client.post(f"/api/mcp-tokens/{record['id']}/revoke", json={})
    with app.state.database.sessions() as db:
        with pytest.raises(ServiceError) as failure:
            mcp_tokens.authenticate(db, principal, clock(), "read")
        assert failure.value.status == 401


def test_migration_downgrade_keeps_existing_business(client: TestClient, app: FastAPI) -> None:
    from alembic import command
    from cryptography.fernet import Fernet
    from pydantic import SecretStr
    from sqlalchemy import text
    from test_platform import setup_task, submit

    from autojobs.migration import migration_config, upgrade
    from autojobs.persistence.models import Base
    from autojobs.persistence.operations import NotificationChannel
    from autojobs.services.notifications import decode

    task, _ = setup_task(client)
    updated = client.put(f"/api/tasks/{task['id']}", json={
        "name": task["name"], "device_id": task["device_id"], "python": task["python"],
        "queue_timeout_seconds": 120, "schedule_enabled": True, "schedule_times": ["08:00"],
    })
    assert updated.status_code == 200 and updated.json()["next_scheduled_at"]
    submit(client, task)
    app.state.settings.notification_key = SecretStr(Fernet.generate_key().decode())
    robot = {"name": "isolated-no-sending", "enabled": True,
             "webhook": "https://oapi.dingtalk.com/robot/send?access_token=synthetic_token_only_12345",
             "secret": "synthetic_secret_only"}
    channel = client.post("/api/notifications/channels", json=robot).json()
    # 只入库，不启动 control/sender，绝无真实钉钉投递。
    assert client.post(f"/api/notifications/channels/{channel['id']}/test", json={}).status_code == 201
    created = token(client)
    assert client.post(f"/api/mcp-tokens/{created['record']['id']}/revoke", json={}).status_code == 200
    tables = {name: table for name, table in Base.metadata.tables.items()
              if name not in {"mcp_tokens", "api_tokens"}}

    def snapshot() -> dict[str, list[Any]]:
        with app.state.database.sessions() as db:
            # 本用例证明0002原有业务列和序列无变化；0004新增列由专门迁移用例验证。
            introduced = {"users": {"role", "is_active"}, "tasks": {"created_by"},
                          "runs": {"api_token_id", "external_request_id"},
                          "audit_events": {"details"}}
            rows = {name: sorted(db.execute(select(*[
                column for column in table.columns
                if column.name not in introduced.get(name, set())
            ])).all(), key=repr) for name, table in tables.items()}
            rows["runs_sequence"] = list(db.execute(text(
                "SELECT last_value, is_called FROM runs_order_number_seq")))
            return rows

    before = snapshot()
    command.downgrade(migration_config(app.state.settings), "0002_platform")
    assert snapshot() == before
    upgrade(app.state.settings)
    assert snapshot() == before
    assert client.get(f"/api/tasks/{task['id']}").status_code == 200
    assert client.get("/api/mcp-tokens").json()["items"] == []
    with app.state.database.sessions() as db:
        saved = db.get(NotificationChannel, channel["id"])
        assert decode(saved, app.state.settings) == {"webhook": robot["webhook"], "secret": robot["secret"], "offline_delay_seconds": 300}


def test_revocation_waits_for_inflight_authorized_transaction(
    client: TestClient, app: FastAPI, clock: Clock,
) -> None:
    login(client)
    created = token(client)
    record = created["record"]
    principal = mcp_tokens.McpPrincipal(record["id"], digest(created["token"]), record["created_by"])
    attempted = Event()
    test_thread = get_ident()

    def observe(connection: Any, cursor: Any, statement: str, parameters: Any,
                context: Any, executemany: bool) -> None:
        if get_ident() != test_thread and "FROM mcp_tokens" in statement and "FOR UPDATE" in statement:
            attempted.set()

    def revoke_concurrently() -> int:
        with TestClient(app, headers=dict(client.headers), cookies=dict(client.cookies)) as second:
            return second.post(f"/api/mcp-tokens/{record['id']}/revoke", json={}).status_code

    engine = app.state.database.engine
    sql_event.listen(engine, "before_cursor_execute", observe)
    try:
        with ThreadPoolExecutor(max_workers=1) as pool:
            with app.state.database.sessions() as db:
                mcp_tokens.authenticate(db, principal, clock(), "tasks:write")
                pending = pool.submit(revoke_concurrently)
                assert attempted.wait(timeout=5)
                with pytest.raises(TimeoutError):
                    pending.result(timeout=0.1)
                db.commit()
            assert pending.result(timeout=5) == 200
    finally:
        sql_event.remove(engine, "before_cursor_execute", observe)
    assert call(client, created["token"], "autojobs_list_devices").status_code == 401
