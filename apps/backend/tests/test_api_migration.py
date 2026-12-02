"""0004→0005旧表全列保持，以及新调用数据存在时拒绝破坏性回退。"""

import pytest
from alembic import command
from conftest import Clock, login
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import text
from test_platform import setup_task, submit

from autojobs.migration import migration_config


def test_api_migration_preserves_legacy_data_and_sequences(client: TestClient, app: FastAPI):
    task, _ = setup_task(client)
    run = submit(client, task)
    assert run["source"] == "manual"
    command.downgrade(migration_config(app.state.settings), "0004_account_ownership")
    def snapshot():
        with app.state.database.engine.connect() as db:
            tables = db.execute(text("SELECT tablename FROM pg_tables WHERE schemaname=current_schema() AND tablename <> 'alembic_version' ORDER BY tablename")).scalars().all()
            return {name: list(db.execute(text(f'SELECT row_to_json(t)::text FROM "{name}" t ORDER BY row_to_json(t)::text COLLATE "C"'))) for name in tables}
    before = snapshot()
    assert len(before["runs"]) == 1
    with app.state.database.engine.connect() as db:
        sequence = db.execute(text("SELECT last_value,is_called FROM runs_order_number_seq")).one()
    command.upgrade(migration_config(app.state.settings), "0005_external_api")
    with app.state.database.engine.connect() as db:
        assert db.execute(text("SELECT last_value,is_called FROM runs_order_number_seq")).one() == sequence
        for name, rows in before.items():
            if name == "runs":
                continue  # runs新增两列，下方逐一比较原列，不忽略旧字段。
            if name == "audit_events":
                old = db.execute(text("SELECT row_to_json(t)::text FROM (SELECT id,occurred_at,actor_id,action,target_id FROM audit_events) t ORDER BY row_to_json(t)::text COLLATE \"C\""))
                assert list(old) == rows
                continue
            assert list(db.execute(text(f'SELECT row_to_json(t)::text FROM "{name}" t ORDER BY row_to_json(t)::text COLLATE "C"'))) == rows
        columns = [r[0] for r in db.execute(text("SELECT column_name FROM information_schema.columns WHERE table_schema=current_schema() AND table_name='runs' AND column_name NOT IN ('api_token_id','external_request_id') ORDER BY ordinal_position"))]
        projection = ','.join('"' + value + '"' for value in columns)
        assert list(db.execute(text(f'SELECT row_to_json(t)::text FROM (SELECT {projection} FROM runs) t ORDER BY row_to_json(t)::text COLLATE "C"'))) == before["runs"]
    assert client.get(f"/api/tasks/{task['id']}").status_code == 200
    command.downgrade(migration_config(app.state.settings), "0004_account_ownership")
    assert snapshot() == before
    command.upgrade(migration_config(app.state.settings), "0005_external_api")


def test_api_token_blocks_downgrade_even_if_revoked(client: TestClient, app: FastAPI, clock: Clock):
    login(client)
    response = client.post("/api/api-tokens", json={"name": "synthetic-keep-evidence"})
    assert response.status_code == 201
    identifier = response.json()["record"]["id"]
    assert client.post(f"/api/api-tokens/{identifier}/revoke", json={}).status_code == 200
    with pytest.raises(RuntimeError, match="禁止降级"):
        command.downgrade(migration_config(app.state.settings), "0004_account_ownership")
    with app.state.database.engine.connect() as db:
        assert db.scalar(text("SELECT version_num FROM alembic_version")) == "0005_external_api"
        assert db.scalar(text("SELECT count(*) FROM api_tokens")) == 1


def test_new_mcp_source_blocks_downgrade_without_api_token(client: TestClient, app: FastAPI):
    from uuid import uuid4

    task, _ = setup_task(client)
    response = client.post(f"/api/tasks/{task['id']}/runs", json={"request_id": str(uuid4())})
    assert response.status_code == 201
    with app.state.database.engine.begin() as db:
        db.execute(text("UPDATE runs SET source='mcp' WHERE id=:id"), {"id": response.json()["id"]})
    with pytest.raises(RuntimeError, match="来源"):
        command.downgrade(migration_config(app.state.settings), "0004_account_ownership")
    with app.state.database.engine.connect() as db:
        assert db.scalar(text("SELECT version_num FROM alembic_version")) == "0005_external_api"
