"""每个测试独占 PostgreSQL schema，真实迁移、连接、事务和行锁。"""

import os
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import create_engine
from sqlalchemy.schema import CreateSchema, DropSchema

from autojobs.main import create_app
from autojobs.migration import upgrade
from autojobs.services.auth import create_admin
from autojobs.settings import Settings

ORIGIN = "http://127.0.0.1:5173"
PASSWORD = "m1a-test-password-only"
MACHINE = {
    "hostname": "test-executor",
    "os_version": "Windows 10",
    "python_version": "3.12.7",
    "agent_version": "0.1.0",
}


class Clock:
    def __init__(self) -> None:
        self.now = datetime(2026, 11, 20, 0, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, seconds: int) -> None:
        self.now += timedelta(seconds=seconds)


@pytest.fixture
def config() -> Iterator[Settings]:
    url = os.environ.get("AUTOJOBS_TEST_DATABASE_URL")
    if not url:
        pytest.skip("需要显式设置隔离 PostgreSQL AUTOJOBS_TEST_DATABASE_URL，不能用 SQLite 代替")
    schema = "autojobs_test_" + uuid.uuid4().hex
    engine = create_engine(url, hide_parameters=True)
    with engine.begin() as connection:
        connection.execute(CreateSchema(schema))
    settings = Settings(
        database_url=SecretStr(url),
        database_schema=schema,
        allowed_origins=[ORIGIN],
        secure_cookies=False,
    )
    try:
        upgrade(settings)
        yield settings
    finally:
        with engine.begin() as connection:
            connection.execute(DropSchema(schema, cascade=True))
        engine.dispose()


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def app(config: Settings, clock: Clock) -> Iterator[FastAPI]:
    application = create_app(config, clock=clock)
    with application.state.database.sessions() as db:
        create_admin(db, "admin_one", PASSWORD, clock())
        create_admin(db, "admin_two", PASSWORD, clock())
    yield application
    application.state.database.close()


@pytest.fixture
def client(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app, base_url="http://127.0.0.1", headers={"Origin": ORIGIN}) as browser:
        yield browser


def login(client: TestClient, username: str = "admin_one") -> dict[str, Any]:
    response = client.post("/api/auth/login", json={"username": username, "password": PASSWORD})
    assert response.status_code == 200, response.text
    client.headers["X-CSRF-Token"] = response.json()["csrf_token"]
    return response.json()


def pair(client: TestClient, name: str = "测试执行电脑") -> dict[str, Any]:
    code = client.post("/api/devices/pairing-codes", json={"name": name})
    assert code.status_code == 201, code.text
    registration = client.post(
        "/api/agent/register", json={"pairing_code": code.json()["code"], "machine": MACHINE}
    )
    assert registration.status_code == 201, registration.text
    return registration.json()


def heartbeat_body(
    sequence: int, *, worker: bool = True, active: dict[str, str] | None = None
) -> dict[str, Any]:
    return {
        "protocol_version": "0.1",
        "sequence": sequence,
        "worker_online": worker,
        "active_run": active,
        "machine": MACHINE,
    }
