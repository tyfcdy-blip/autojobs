"""旧数据保留、创建者证据边界和回退权限保护。"""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from alembic import command
from conftest import Clock, login
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from test_platform import setup_task

from autojobs.migration import migration_config, upgrade
from autojobs.persistence.models import AuditEvent, User
from autojobs.persistence.operations import Task


def test_legacy_tasks_backfill_only_unambiguous_creation_evidence(
    client: TestClient, app: FastAPI, clock: Clock,
) -> None:
    first, _ = setup_task(client)
    configuration = {key: first[key] for key in ("name", "device_id", "python", "queue_timeout_seconds")}
    conflict = client.post("/api/tasks", json={**configuration, "name": "ambiguous-owner"}).json()
    unknown = client.post("/api/tasks", json={**configuration, "name": "missing-owner"}).json()
    with app.state.database.sessions() as db:
        original = db.scalar(select(User).where(User.username == "admin_one"))
        other = db.scalar(select(User).where(User.username == "admin_two"))
        owner_id = original.id
        db.add(AuditEvent(occurred_at=clock(), actor_id=other.id, action="task_saved", target_id=conflict["id"]))
        db.execute(text("DELETE FROM audit_events WHERE target_id = :identifier"), {"identifier": unknown["id"]})
        db.commit()
    command.downgrade(migration_config(app.state.settings), "0003_mcp_tokens")

    def legacy_snapshot() -> dict[str, list[Any]]:
        with app.state.database.sessions() as db:
            return {table: list(db.execute(text(query))) for table, query in {
                "tasks": "SELECT id,name,device_id,configuration,current_version_id,environment,next_scheduled_at,created_at,updated_at FROM tasks ORDER BY id",
                "users": "SELECT id,username,password_hash,created_at FROM users ORDER BY id",
                "sequence": "SELECT last_value,is_called FROM runs_order_number_seq",
            }.items()}

    identifiers = {}
    with app.state.database.sessions() as db:
        for profile in ("operator", "readonly", "admin"):
            identifier = str(uuid.uuid4())
            identifiers[profile] = identifier
            db.execute(text("""INSERT INTO mcp_tokens
                (id,name,token_hash,prefix,profile,scopes,created_by,created_at,expires_at)
                VALUES (:id,:name,:digest,:prefix,:profile,CAST(:scopes AS jsonb),:owner,:created,:expires)
            """), {"id": identifier, "name": profile, "digest": uuid.uuid4().hex * 2,
                    "prefix": "synthetic", "profile": profile, "scopes": '["read"]',
                    "owner": owner_id, "created": clock(), "expires": datetime.now(UTC) + timedelta(hours=1)})
        db.commit()
    before = legacy_snapshot()
    upgrade(app.state.settings)
    assert legacy_snapshot() == before
    with app.state.database.sessions() as db:
        assert db.get(Task, first["id"]).created_by == owner_id
        assert db.get(Task, conflict["id"]).created_by is None
        assert db.get(Task, unknown["id"]).created_by is None
        assert all(u.role == "admin" and u.is_active for u in db.scalars(select(User)))
        scopes = dict(db.execute(text("SELECT profile,data_scope FROM mcp_tokens")).all())
        assert scopes == {"operator": "personal", "readonly": "personal", "admin": "platform"}
    with pytest.raises(RuntimeError, match="禁止降级"):
        command.downgrade(migration_config(app.state.settings), "0003_mcp_tokens")
    assert legacy_snapshot() == before
    with app.state.database.sessions() as db:
        db.execute(text("UPDATE mcp_tokens SET revoked_at = now()"))
        db.execute(text("UPDATE users SET role = 'member' WHERE username = 'admin_two'"))
        db.commit()
    with pytest.raises(RuntimeError, match="禁止降级"):
        command.downgrade(migration_config(app.state.settings), "0003_mcp_tokens")
    with app.state.database.sessions() as db:
        db.execute(text("UPDATE users SET role = 'admin' WHERE username = 'admin_two'"))
        db.commit()
    command.downgrade(migration_config(app.state.settings), "0003_mcp_tokens")
    upgrade(app.state.settings)
    assert legacy_snapshot() == before
    login(client)
    assert client.get(f"/api/tasks/{first['id']}").status_code == 200
