from concurrent.futures import ThreadPoolExecutor

from conftest import ORIGIN, PASSWORD, Clock, login, pair
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select

from autojobs.persistence.models import AuditEvent, LoginSession, User
from autojobs.services.auth import COOKIE_NAME, digest


def test_two_admin_accounts_and_cookie_session_logout(client: TestClient, app: FastAPI) -> None:
    for username in ("admin_one", "admin_two"):
        response = client.post("/api/auth/login", json={"username": username, "password": PASSWORD})
        assert response.status_code == 200
        cookie = response.headers["set-cookie"].lower()
        assert "httponly" in cookie and "samesite=lax" in cookie
        assert response.json()["user"]["role"] == "admin"
        assert client.get("/api/auth/session").json() == response.json()
        token = client.cookies[COOKIE_NAME]
        client.headers["X-CSRF-Token"] = response.json()["csrf_token"]
        assert client.post("/api/auth/logout", json={}).status_code == 204
        assert client.get("/api/auth/session").status_code == 401
        with app.state.database.sessions() as db:
            assert db.get(LoginSession, digest(token)).revoked_at is not None
            user = db.scalar(select(User).where(User.username == username))
            assert user.password_hash.startswith("$argon2id$")
            assert PASSWORD not in user.password_hash
    with app.state.database.sessions() as db:
        actions = db.scalars(select(AuditEvent.action)).all()
        assert (
            actions.count("admin_created") == actions.count("login") == actions.count("logout") == 2
        )


def test_session_rotation_expiry_and_authorization_separation(
    client: TestClient, clock: Clock
) -> None:
    login(client)
    old_cookie = client.cookies[COOKIE_NAME]
    login(client)
    new_cookie = client.cookies[COOKIE_NAME]
    assert old_cookie != new_cookie
    client.cookies.set(COOKIE_NAME, old_cookie, domain="127.0.0.1", path="/")
    assert client.get("/api/auth/session").status_code == 401
    client.cookies.set(COOKIE_NAME, new_cookie, domain="127.0.0.1", path="/")
    device = pair(client)
    assert client.get("/api/agent/self").status_code == 401
    client.cookies.clear()
    assert (
        client.get(
            "/api/devices", headers={"Authorization": "Bearer " + device["device_token"]}
        ).status_code
        == 401
    )
    client.cookies.set(COOKIE_NAME, new_cookie)
    clock.advance(43200)
    assert client.get("/api/auth/session").status_code == 401


def test_origin_csrf_json_validation_and_secret_redaction(client: TestClient) -> None:
    payload = {"username": "admin_one", "password": PASSWORD}
    assert (
        client.post(
            "/api/auth/login", json=payload, headers={"Origin": "https://untrusted.invalid"}
        ).status_code
        == 403
    )
    assert client.post("/api/auth/login", content="username=x").status_code == 415
    bad = client.post("/api/auth/login", json={**payload, "secret_extra": PASSWORD})
    assert bad.status_code == 422 and PASSWORD not in bad.text
    bad_password = client.post("/api/auth/login", json={**payload, "password": "wrong-password"})
    assert bad_password.status_code == 401 and "wrong-password" not in bad_password.text
    login(client)
    client.headers.pop("X-CSRF-Token")
    assert client.post("/api/devices/pairing-codes", json={"name": "PC"}).status_code == 403
    client.headers["X-CSRF-Token"] = "not-a-csrf"
    assert client.post("/api/auth/logout", json={}).status_code == 403
    assert client.get("/api/auth/session").status_code == 200
    large = client.post(
        "/api/auth/login", content=b"x" * 65537, headers={"Content-Type": "application/json"}
    )
    assert large.status_code == 413


def test_login_limit_database_persistence_and_window(
    client: TestClient, app: FastAPI, clock: Clock
) -> None:
    app.state.settings.login_limit = 2
    payload = {"username": "admin_one", "password": "incorrect"}
    assert client.post("/api/auth/login", json=payload).status_code == 401
    assert client.post("/api/auth/login", json=payload).status_code == 401
    with TestClient(app, headers={"Origin": ORIGIN}) as second:
        assert second.post("/api/auth/login", json=payload).status_code == 429
    clock.advance(60)
    assert client.post("/api/auth/login", json=payload).status_code == 401


def test_concurrent_login_attempts_cannot_bypass_limit(app: FastAPI) -> None:
    app.state.settings.login_limit = 2

    def attempt(_: int) -> int:
        with TestClient(app, headers={"Origin": ORIGIN}) as requester:
            return requester.post(
                "/api/auth/login", json={"username": "admin_one", "password": "wrong"}
            ).status_code

    with ThreadPoolExecutor(max_workers=4) as executor:
        statuses = list(executor.map(attempt, range(4)))
    assert sorted(statuses) == [401, 401, 429, 429]


def test_surrogate_inputs_are_rejected_without_secret_echo(client: TestClient) -> None:
    import json

    for payload in (
        {"username": "admin\ud800", "password": PASSWORD},
        {"username": "admin_one", "password": "secret\ud800"},
    ):
        response = client.post(
            "/api/auth/login",
            content=json.dumps(payload),
            headers={"Content-Type": "application/json"},
        )
        assert response.status_code == 422 and "secret" not in response.text
    login(client)
    response = client.post(
        "/api/devices/pairing-codes",
        content=json.dumps({"name": "computer\ud800"}),
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 422 and "computer" not in response.text


def test_secure_cookie_on_https_by_default(client: TestClient, app: FastAPI) -> None:
    app.state.settings.secure_cookies = True
    response = client.post("/api/auth/login", json={"username": "admin_one", "password": PASSWORD})
    assert "secure" in response.headers["set-cookie"].lower()
    assert client.get("/api/auth/session").status_code == 401
