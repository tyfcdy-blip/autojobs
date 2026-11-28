"""真实 PostgreSQL 逻辑备份恢复；只使用本机独立测试 schema。"""

import json
import os
import secrets
import subprocess
import uuid
from datetime import UTC, datetime
from pathlib import Path

from autojobs.main import create_app
from autojobs.migration import upgrade
from autojobs.persistence.database import Database
from autojobs.services.auth import create_admin
from autojobs.settings import Settings
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url

ROOT = Path(__file__).resolve().parents[2]


def test_dump_restore_preserves_accounts_identity_and_replay() -> None:
    config_path = Path(os.environ.get(
        "AUTOJOBS_E2E_DATABASE_CONFIG", ROOT / "data/tmp/m1a-database-config.json"))
    url = json.loads(config_path.read_text(encoding="utf-8"))["url"]
    parsed = make_url(url)
    assert parsed.host in {"127.0.0.1", "localhost", "::1"}
    assert parsed.database == "autojobs_dev" and parsed.port == 54329
    schema = "autojobs_restore_" + uuid.uuid4().hex
    dump_path = "/tmp/" + schema + ".dump"
    container = "autojobs-m1a-local-postgres-1"
    engine = create_engine(url, hide_parameters=True)
    settings = Settings(database_url=url, database_schema=schema, secure_cookies=False)
    password = secrets.token_urlsafe(24)
    with engine.begin() as connection:
        connection.execute(text(f'CREATE SCHEMA "{schema}"'))
    try:
        upgrade(settings)
        database = Database(settings)
        try:
            with database.sessions() as session:
                create_admin(session, "restore_admin", password, datetime.now(UTC))
        finally:
            database.close()
        with TestClient(create_app(settings)) as client:
            login = client.post("/api/auth/login", json={"username": "restore_admin", "password": password},
                                headers={"Origin": "http://127.0.0.1:5173"})
            assert login.status_code == 200
            write_headers = {"Origin": "http://127.0.0.1:5173",
                             "X-CSRF-Token": login.json()["csrf_token"]}
            code = client.post("/api/devices/pairing-codes", json={"name": "备份恢复测试电脑"},
                               headers=write_headers).json()["code"]
            machine = {"hostname": "synthetic-backup", "os_version": "Windows test",
                       "python_version": "3.12", "agent_version": "0.2.0"}
            registration = client.post("/api/agent/register", json={"pairing_code": code, "machine": machine})
            assert registration.status_code == 201
            token = registration.json()["device_token"]
            identity = registration.json()["device_id"]
            report = {"protocol_version": "0.1", "sequence": 1, "worker_online": True,
                      "active_run": {"run_id": "backup-run", "task_id": "backup-task", "state": "running"},
                      "machine": machine}
            receipt = client.post("/api/agent/heartbeat", json=report,
                                  headers={"Authorization": "Bearer " + token})
            assert receipt.status_code == 200
            original = client.get("/api/devices/" + identity).json()
        subprocess.run(["docker", "exec", container, "pg_dump", "-U", "autojobs_local",
                        "-d", "autojobs_dev", "--schema", schema, "--format=custom",
                        "--file", dump_path], check=True, capture_output=True, timeout=30)
        with engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
        subprocess.run(["docker", "exec", container, "pg_restore", "-U", "autojobs_local",
                        "-d", "autojobs_dev", "--exit-on-error", dump_path],
                       check=True, capture_output=True, timeout=30)
        with TestClient(create_app(settings)) as client:
            login = client.post("/api/auth/login", json={"username": "restore_admin", "password": password},
                                headers={"Origin": "http://127.0.0.1:5173"})
            assert login.status_code == 200
            restored = client.get("/api/devices/" + identity).json()
            for key in ("id", "name", "last_sequence", "last_active_run", "last_seen_at"):
                assert restored[key] == original[key]
            replay = client.post("/api/agent/heartbeat", json=report,
                                 headers={"Authorization": "Bearer " + token})
            assert replay.status_code == 200 and replay.json() == receipt.json()
            reused = client.post("/api/agent/register", json={"pairing_code": code, "machine": machine})
            assert reused.status_code == 400
    finally:
        with engine.begin() as connection:
            connection.execute(text(f'DROP SCHEMA IF EXISTS "{schema}" CASCADE'))
        engine.dispose()
        subprocess.run(["docker", "exec", container, "rm", "-f", dump_path],
                       check=True, capture_output=True, timeout=10)
