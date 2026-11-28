"""显式迁移、失败回滚、重启恢复和 schema 一致性。"""

from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from conftest import MACHINE, ORIGIN, Clock, heartbeat_body, login, pair
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import inspect, select, text

from autojobs.main import create_app
from autojobs.migration import migration_config, upgrade
from autojobs.persistence.database import Database
from autojobs.persistence.models import Base, Device, PairingCode, User
from autojobs.settings import Settings


def test_migration_matches_models_and_downgrade_reupgrade(config: Settings) -> None:
    database = Database(config)
    with database.engine.connect() as connection:
        context = MigrationContext.configure(connection)
        assert compare_metadata(context, Base.metadata) == []
    command.downgrade(migration_config(config), "base")
    with database.engine.connect() as connection:
        assert inspect(connection).get_table_names() == ["alembic_version"]
    upgrade(config)
    with database.engine.connect() as connection:
        assert set(Base.metadata.tables).issubset(inspect(connection).get_table_names())
    database.close()


def test_registration_rollback_on_database_constraint_failure(
    client: TestClient, app: FastAPI
) -> None:
    login(client)
    code = client.post("/api/devices/pairing-codes", json={"name": "transaction"}).json()["code"]
    # 真实数据库约束制造插入失败，验证消费标记也回滚，不 mock 注册逻辑。
    with app.state.database.engine.begin() as connection:
        connection.execute(
            text(
                "ALTER TABLE devices ADD CONSTRAINT reject_registration CHECK (name <> 'transaction')"
            )
        )
    payload = {"pairing_code": code, "machine": MACHINE}
    response = client.post("/api/agent/register", json=payload)
    assert response.status_code == 503 and code not in response.text
    with app.state.database.sessions() as db:
        assert db.scalar(select(PairingCode)).consumed_at is None
        assert db.scalar(select(Device)) is None
    with app.state.database.engine.begin() as connection:
        connection.execute(text("ALTER TABLE devices DROP CONSTRAINT reject_registration"))
    assert client.post("/api/agent/register", json=payload).status_code == 201


def test_restarted_application_recovers_sessions_device_sequence_and_receipt(
    client: TestClient, config: Settings, clock: Clock
) -> None:
    login(client)
    device = pair(client)
    headers = {"Authorization": "Bearer " + device["device_token"]}
    report = heartbeat_body(1)
    receipt = client.post("/api/agent/heartbeat", headers=headers, json=report).json()
    clock.advance(60)
    replacement = create_app(config, clock=clock)
    with TestClient(
        replacement, base_url="http://127.0.0.1", headers={"Origin": ORIGIN}, cookies=client.cookies
    ) as restarted:
        assert restarted.get("/api/auth/session").status_code == 200
        assert restarted.get("/api/agent/self", headers=headers).json()["last_sequence"] == 1
        assert (
            restarted.post("/api/agent/heartbeat", headers=headers, json=report).json() == receipt
        )
        assert not restarted.get("/api/devices/" + device["device_id"]).json()["online"]


def test_create_admin_rejects_duplicate_without_partial_audit(app: FastAPI, clock: Clock) -> None:
    import pytest

    from autojobs.errors import ServiceError
    from autojobs.services.auth import create_admin

    with app.state.database.sessions() as db:
        with pytest.raises(ServiceError) as rejected:
            create_admin(db, "admin_one", "another-test-password", clock())
        assert rejected.value.status == 409
        assert len(db.scalars(select(User)).all()) == 2


def test_database_timeouts_are_configured(config: Settings) -> None:
    database = Database(config)
    with database.engine.connect() as connection:
        assert connection.scalar(text("SHOW statement_timeout")) == "10s"
        assert connection.scalar(text("SHOW lock_timeout")) == "5s"
    database.close()
