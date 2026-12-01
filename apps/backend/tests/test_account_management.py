"""真实隔离数据库的账号、令牌权限与生命周期并发验证。"""

import json
import uuid
from concurrent.futures import ThreadPoolExecutor, TimeoutError
from threading import Barrier, Event, get_ident
from typing import Any

import pytest
from conftest import ORIGIN, PASSWORD, Clock, login
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import event as sql_event
from sqlalchemy import select
from test_mcp_tokens import call, token

from autojobs.persistence.models import User
from autojobs.services import auth


def member(client: TestClient, name: str = "member_one") -> dict[str, Any]:
    response = client.post("/api/accounts", json={"username": name, "password": PASSWORD})
    assert response.status_code == 201, response.text
    return response.json()


def browser(app: FastAPI) -> TestClient:
    return TestClient(app, base_url="http://127.0.0.1", headers={"Origin": ORIGIN})


def test_admin_account_crud_and_member_denials(client: TestClient, app: FastAPI) -> None:
    login(client)
    account = member(client)
    assert account["role"] == "member" and account["is_active"] is True
    listed = client.get("/api/accounts").json()
    assert listed["total"] == 3 and PASSWORD not in json.dumps(listed)
    assert "password_hash" not in json.dumps(listed)
    assert client.get("/api/accounts?page=2&page_size=2").json()["items"] == listed["items"][2:]
    assert client.get("/api/accounts?page_size=101").status_code == 422
    assert client.post("/api/accounts", json={"username": account["username"], "password": PASSWORD}).status_code == 409
    with browser(app) as other:
        assert login(other, account["username"])["user"]["role"] == "member"
        assert other.get("/api/accounts").status_code == 403
        assert other.post("/api/accounts", json={"username": "unwanted", "password": PASSWORD}).status_code == 403
        assert other.put(f"/api/accounts/{account['id']}", json={"role": "admin", "is_active": True}).status_code == 403
        assert other.post(f"/api/accounts/{account['id']}/reset-password", json={"password": PASSWORD}).status_code == 403
        for body in ({"profile": "admin"}, {"profile": "readonly", "data_scope": "platform"},
                     {"profile": "operator", "data_scope": "platform"}):
            assert other.post("/api/mcp-tokens", json={"name": "blocked", **body}).status_code == 403
        assert token(other)["record"]["data_scope"] == "personal"
        assert token(other, "readonly")["record"]["data_scope"] == "personal"


@pytest.mark.parametrize("change", [
    {"username": "A"}, {"password": "short"}, {"password": "x" * 129},
    {"password": 12345}, {"role": "owner"}, {"is_active": True}, {"created_by": "forged"},
])
def test_invalid_account_inputs_do_not_leak_password(client: TestClient, change: dict[str, Any]) -> None:
    login(client)
    response = client.post("/api/accounts", json={"username": "invalid_test", "password": PASSWORD, **change})
    assert response.status_code == 422 and PASSWORD not in response.text
    assert client.get("/api/accounts").json()["total"] == 2


def test_cookie_csrf_and_self_protection(client: TestClient) -> None:
    identity = login(client)["user"]
    for payload in ({"role": "member", "is_active": True}, {"role": "admin", "is_active": False}):
        response = client.put(f"/api/accounts/{identity['id']}", json=payload)
        assert response.status_code == 409 and "SELF_ACCOUNT_CHANGE_FORBIDDEN" in response.text
    unknown = client.put(f"/api/accounts/{uuid.uuid4()}", json={"role": "member", "is_active": True})
    assert unknown.status_code == 404
    client.headers.pop("X-CSRF-Token")
    assert client.post("/api/accounts", json={"username": "blocked", "password": PASSWORD}).status_code == 403


@pytest.mark.parametrize("operation", ["disable", "role", "password"])
def test_account_changes_revoke_sessions_and_tokens(
    client: TestClient, app: FastAPI, operation: str,
) -> None:
    login(client)
    account = member(client)
    with browser(app) as other:
        login(other, account["username"])
        created = token(other)
        if operation == "password":
            response = client.post(f"/api/accounts/{account['id']}/reset-password", json={"password": "changed-test-password-only"})
        else:
            response = client.put(f"/api/accounts/{account['id']}", json={
                "role": "admin" if operation == "role" else "member", "is_active": operation != "disable"})
        assert response.status_code == 200
        assert other.get("/api/auth/session").status_code == 401
        assert call(other, created["token"], "autojobs_session").status_code == 401
        old_login = other.post("/api/auth/login", json={"username": account["username"], "password": PASSWORD})
        assert old_login.status_code == (200 if operation == "role" else 401)
        if operation == "disable":
            assert client.put(f"/api/accounts/{account['id']}", json={"role": "member", "is_active": True}).status_code == 200
            assert other.post("/api/auth/login", json={"username": account["username"], "password": PASSWORD}).status_code == 200
        if operation == "password":
            assert other.post("/api/auth/login", json={"username": account["username"], "password": "changed-test-password-only"}).status_code == 200
        assert call(other, created["token"], "autojobs_session").status_code == 401


def test_tokens_owned_by_issuer_and_platform_readonly(client: TestClient, app: FastAPI) -> None:
    login(client)
    first, second = member(client), member(client, "member_two")
    platform = token(client, "readonly", data_scope="platform")
    assert platform["record"]["data_scope"] == "platform"
    assert platform["record"]["created_by_username"] == "admin_one"
    assert "platform" in call(client, platform["token"], "autojobs_session").text
    assert "MCP_SCOPE_DENIED" in call(client, platform["token"], "autojobs_create_pairing_code", {"name": "blocked"}).text
    with browser(app) as one, browser(app) as two:
        login(one, first["username"])
        mine = token(one)
        login(two, second["username"])
        assert two.get("/api/mcp-tokens").json()["total"] == 0
        assert two.post(f"/api/mcp-tokens/{mine['record']['id']}/revoke", json={}).status_code == 404
        assert one.get("/api/mcp-tokens").json()["items"][0]["id"] == mine["record"]["id"]
        assert client.get("/api/mcp-tokens").json()["total"] == 2
        assert client.post(f"/api/mcp-tokens/{mine['record']['id']}/revoke", json={}).status_code == 200


def test_two_admins_cannot_concurrently_disable_each_other(client: TestClient, app: FastAPI) -> None:
    first = login(client)["user"]
    with browser(app) as second_browser:
        second = login(second_browser, "admin_two")["user"]
        barrier = Barrier(2)

        def disable(browser: TestClient, target: str) -> int:
            barrier.wait(timeout=5)
            return browser.put(f"/api/accounts/{target}", json={"role": "admin", "is_active": False}).status_code

        with ThreadPoolExecutor(max_workers=2) as pool:
            one = pool.submit(disable, client, second["id"])
            two = pool.submit(disable, second_browser, first["id"])
            assert sorted([one.result(timeout=10), two.result(timeout=10)]) == [200, 401]
    with app.state.database.sessions() as db:
        remaining = db.scalars(select(User).where(User.role == "admin", User.is_active.is_(True))).all()
        assert len(remaining) == 1


def test_disable_waits_for_inflight_authenticated_transaction(
    client: TestClient, app: FastAPI, clock: Clock,
) -> None:
    login(client)
    account = member(client)
    with browser(app) as other:
        login(other, account["username"])
        cookie = other.cookies[auth.COOKIE_NAME]
        attempted = Event()
        thread = get_ident()

        def observe(connection: Any, cursor: Any, statement: str, parameters: Any,
                    context: Any, executemany: bool) -> None:
            if get_ident() != thread and "FROM users" in statement and "FOR UPDATE" in statement:
                attempted.set()

        engine = app.state.database.engine
        sql_event.listen(engine, "before_cursor_execute", observe)
        try:
            with ThreadPoolExecutor(max_workers=1) as pool:
                with app.state.database.sessions() as db:
                    auth.authenticate(db, cookie, clock())
                    future = pool.submit(client.put, f"/api/accounts/{account['id']}",
                        json={"role": "member", "is_active": False})
                    assert attempted.wait(3)
                    with pytest.raises(TimeoutError):
                        future.result(timeout=0.1)
                    db.commit()
                assert future.result(timeout=5).status_code == 200
            assert other.get("/api/auth/session").status_code == 401
        finally:
            sql_event.remove(engine, "before_cursor_execute", observe)


@pytest.mark.parametrize("operation", ["password", "role"])
def test_account_change_already_holds_lock_rejects_waiting_old_cookie(
    client: TestClient, app: FastAPI, operation: str,
) -> None:
    login(client)
    account = member(client)
    with browser(app) as other:
        login(other, account["username"])
        old_cookie_hash = auth.digest(other.cookies[auth.COOKIE_NAME])
        change_holds_lock, auth_waiting, allow_commit = Event(), Event(), Event()

        def observe(connection: Any, cursor: Any, statement: str, parameters: Any,
                    context: Any, executemany: bool) -> None:
            if statement.startswith("UPDATE login_sessions"):
                # 此时真实变更服务已经拿到目标User排他锁，并完成角色/密码UPDATE。
                change_holds_lock.set()
                assert allow_commit.wait(3), "测试未允许账号变更继续提交"
            if ("FOR SHARE OF users" in statement and isinstance(parameters, dict)
                    and old_cookie_hash in parameters.values()):
                auth_waiting.set()

        def change_account() -> int:
            if operation == "password":
                return client.post(f"/api/accounts/{account['id']}/reset-password",
                    json={"password": "changed-test-password-only"}).status_code
            return client.put(f"/api/accounts/{account['id']}",
                              json={"role": "admin", "is_active": True}).status_code

        engine = app.state.database.engine
        sql_event.listen(engine, "before_cursor_execute", observe)
        try:
            with ThreadPoolExecutor(max_workers=2) as pool:
                changing = pool.submit(change_account)
                try:
                    assert change_holds_lock.wait(3)
                    waiting = pool.submit(other.get, "/api/auth/session")
                    assert auth_waiting.wait(3)
                    with pytest.raises(TimeoutError):
                        waiting.result(timeout=0.1)
                finally:
                    allow_commit.set()
                assert changing.result(timeout=5) == 200
                assert waiting.result(timeout=5).status_code == 401
            assert other.get("/api/auth/session").status_code == 401
        finally:
            allow_commit.set()
            sql_event.remove(engine, "before_cursor_execute", observe)
