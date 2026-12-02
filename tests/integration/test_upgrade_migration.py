"""迁移进程内的固定设置、连接身份与事务门禁；不连接真实数据库。"""

import json
import sys
from contextlib import contextmanager
from pathlib import Path

import pytest
from pydantic import SecretStr

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "config/deploy"))
import upgrade_probe as probe


@pytest.fixture
def migration_guard(monkeypatch):
    from alembic import command
    from autojobs.persistence import database
    from autojobs.settings import Settings

    settings = Settings(
        database_url=SecretStr(
            "postgresql+psycopg://autojobs:synthetic@fixture/autojobs"
        )
    )
    identity = {
        "database": "autojobs",
        "user": "autojobs",
        "schema": "public",
        "comment": "autojobs-install:fixture",
    }
    expected = {
        "identity": identity,
        "settings_sha256": probe.settings_digest(settings),
        "environment_sha256": probe.environment_digest(),
    }
    observed = {
        "events": [],
        "identity": dict(identity),
        "revision": "0004_account_ownership",
        "settings": settings,
    }

    class QueryResult:
        def one(self):
            return tuple(
                observed["identity"][key] for key in ("database", "user", "comment")
            )

        def scalars(self):
            return [observed["revision"]]

    class Connection:
        def execute(self, query):
            observed["events"].append("read")
            return QueryResult()

    connection = Connection()

    class Engine:
        @contextmanager
        def begin(self):
            observed["events"].append("begin")
            try:
                yield connection
            except Exception:
                observed["events"].append("rollback")
                raise
            else:
                observed["events"].append("commit")

    class Database:
        def __init__(self, configured):
            assert configured is observed["settings"]
            observed["events"].append("connect")
            self.engine = Engine()

        def close(self):
            observed["events"].append("close")

    def load_settings():
        observed["events"].append("settings")
        return observed["settings"]

    def upgrade(configuration, target):
        assert configuration.attributes["connection"] is connection
        assert configuration.attributes["settings"] is observed["settings"]
        assert target == "0005_external_api"
        observed["events"].append("write")
        if observed.get("fail_write"):
            raise RuntimeError("synthetic-private-connection-details")

    monkeypatch.setattr("autojobs.settings.Settings", load_settings)
    monkeypatch.setattr(database, "Database", Database)
    monkeypatch.setattr(command, "upgrade", upgrade)
    return expected, observed


@pytest.mark.parametrize("change", ["database_url", "environment", "effective_setting"])
def test_changed_settings_rejected_before_database_connection(
    migration_guard, monkeypatch, change
):
    expected, observed = migration_guard
    if change == "database_url":
        observed["settings"] = observed["settings"].model_copy(
            update={
                "database_url": SecretStr(
                    "postgresql+psycopg://autojobs:synthetic@other/unrelated"
                )
            }
        )
    elif change == "effective_setting":
        observed["settings"] = observed["settings"].model_copy(
            update={"heartbeat_interval_seconds": 71}
        )
    else:
        monkeypatch.setenv("AUTOJOBS_SYNTHETIC_DRIFT", "changed-after-probe")
    with pytest.raises(probe.ProbeError, match="MIGRATION_SETTINGS_CHANGED"):
        probe.guarded_migrate(expected)
    assert observed["events"] == ["settings"]


@pytest.mark.parametrize("field", ["database", "user", "comment"])
def test_wrong_database_identity_rejected_before_any_alembic_write(
    migration_guard, field
):
    expected, observed = migration_guard
    observed["identity"][field] = "unrelated"
    with pytest.raises(probe.ProbeError, match="MIGRATION_IDENTITY_MISMATCH"):
        probe.guarded_migrate(expected)
    assert observed["events"] == [
        "settings",
        "connect",
        "begin",
        "read",
        "rollback",
        "close",
    ]


def test_unknown_revision_rejected_without_writes(migration_guard):
    expected, observed = migration_guard
    observed["revision"] = "unknown"
    with pytest.raises(probe.ProbeError, match="MIGRATION_SOURCE_MISMATCH"):
        probe.guarded_migrate(expected)
    assert "write" not in observed["events"]
    assert observed["events"][-2:] == ["rollback", "close"]


@pytest.mark.parametrize("revision", ["0004_account_ownership", "0005_external_api"])
def test_migration_uses_the_verified_settings_and_same_connection(
    migration_guard, revision
):
    expected, observed = migration_guard
    observed["revision"] = revision
    assert probe.guarded_migrate(expected) == {
        "ok": True,
        "revision": ["0005_external_api"],
    }
    assert observed["events"] == [
        "settings",
        "connect",
        "begin",
        "read",
        "read",
        "write",
        "commit",
        "close",
    ]


def test_failed_migration_rolls_back_and_cli_hides_private_error(
    migration_guard, capsys
):
    expected, observed = migration_guard
    observed["fail_write"] = True
    assert probe.main(["--migrate", json.dumps(expected)]) == 1
    output = capsys.readouterr().out
    assert "synthetic-private" not in output and "PROBE_FAILED" in output
    assert observed["events"][-3:] == ["write", "rollback", "close"]


@pytest.mark.parametrize("revision", ["0002_platform", "0003_mcp_tokens"])
def test_legacy_sources_rejected_without_migration(migration_guard, revision):
    expected, observed = migration_guard
    observed["revision"] = revision
    with pytest.raises(probe.ProbeError, match="MIGRATION_SOURCE_MISMATCH"):
        probe.guarded_migrate(expected)
    assert "write" not in observed["events"]
    assert observed["events"][-2:] == ["rollback", "close"]
