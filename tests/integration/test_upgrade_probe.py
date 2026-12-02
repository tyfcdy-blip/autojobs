"""升级探针计划：散列完整性/边界、真实配置校验、只读与秘密保护。

UP-01 单次迭代行散列，区分边界、顺序、字节内容和空表。
UP-02 Settings及环境秘密只参与摘要，不输出原文；未知环境项仍受保护。
UP-03 标识符引用防注入，拒绝空和控制字符。
UP-04 使用真实TaskInput/每日及Cron规则校验旧配置，保留未知JSON字段。
UP-05 使用真实Fernet解密；错误密钥拒绝且不产生网络请求。
UP-06 入口异常脱敏，stdin脚本入口能够执行；事务必须只读且可重复读。
UP-07 大行游标只预取一行；序列摘要覆盖类型、起点、增量、边界、缓存、循环及状态。
真实PostgreSQL前后快照、只读数据库拒写及旧镜像验证由主线隔离集成执行。
本文件不连接本机或生产数据库，Mock仅隔离连接边界。
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from autojobs.errors import ServiceError
from cryptography.fernet import Fernet
from pydantic import SecretStr

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "config/deploy"))
import upgrade_probe as probe


def test_stream_fingerprint_frames_rows_and_consumes_once() -> None:
    rows = iter([("甲",), ("乙",)])
    actual = probe.fingerprint_rows(rows)
    checksum = hashlib.sha256()
    for value in ("甲", "乙"):
        content = value.encode()
        checksum.update(len(content).to_bytes(8, "big"))
        checksum.update(content)
    assert actual == {"count": 2, "sha256": checksum.hexdigest()}
    assert list(rows) == []
    assert probe.fingerprint_rows(iter([("ab",), ("c",)])) != probe.fingerprint_rows(
        iter([("a",), ("bc",)])
    )
    assert probe.fingerprint_rows(iter([("a",), ("b",)])) != probe.fingerprint_rows(
        iter([("b",), ("a",)])
    )
    assert probe.fingerprint_rows(iter([]))["count"] == 0


@pytest.mark.parametrize("column_type", ["bytea", "text"])
def test_table_cursor_limits_large_row_prefetch(column_type: str) -> None:
    # 连接边界被隔离；SQLAlchemy执行选项及实际散列逻辑不Mock。
    json_rows = [('{"id":1,"payload":"' + "a" * 1024 * 1024 + '"}',), ('{"id":2}',)]
    observed_batches: list[int] = []

    class Connection:
        def execute(self, statement, parameters=None):
            sql = str(statement)
            if "format_type(atttypid" in sql:
                return [("id", "integer", True), ("payload", column_type, False)]
            if "pg_index" in sql:
                return SimpleNamespace(scalars=lambda: ["id"])
            assert "FROM ONLY" in sql and 'ORDER BY "id"' in sql
            observed_batches.append(statement.get_execution_options()["yield_per"])
            return contextlib.nullcontext(iter(json_rows))

    actual = probe.table_snapshot(Connection(), "public", "task_versions", 123)
    expected = probe.fingerprint_rows(iter(json_rows))
    assert actual["count"] == expected["count"] == 2
    assert actual["sha256"] == expected["sha256"]
    assert observed_batches == [1]


@pytest.mark.parametrize("field_index", range(9))
def test_sequence_digest_covers_configuration_and_state(field_index: int) -> None:
    configuration = ["bigint", 1, 1, 1, 9223372036854775807, 1, False]
    state = [15, True]

    class Connection:
        def execute(self, statement, parameters=None):
            sql = str(statement)
            if "pg_catalog.pg_sequence" in sql:
                for field in (
                    "seqtypid",
                    "seqstart",
                    "seqincrement",
                    "seqmin",
                    "seqmax",
                    "seqcache",
                    "seqcycle",
                ):
                    assert field in sql
                assert parameters == {"oid": 123}
                return SimpleNamespace(one=lambda: tuple(configuration))
            assert 'FROM "public"."runs_order_number_seq"' in sql
            assert "last_value,is_called" in sql
            return SimpleNamespace(one=lambda: tuple(state))

    before = probe.sequence_snapshot(
        Connection(), "public", "runs_order_number_seq", 123
    )
    assert before == probe.secret_digest(
        {"configuration": configuration, "state": state}
    )
    target, index = (
        (configuration, field_index) if field_index < 7 else (state, field_index - 7)
    )
    value = target[index]
    target[index] = (
        (not value)
        if isinstance(value, bool)
        else ("integer" if isinstance(value, str) else value + 1)
    )
    after = probe.sequence_snapshot(
        Connection(), "public", "runs_order_number_seq", 123
    )
    assert before != after


def test_settings_and_environment_hash_real_secrets(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    first = {
        "database": SecretStr("synthetic-password-A"),
        "nested": [SecretStr("key-A")],
    }
    second = {
        "database": SecretStr("synthetic-password-B"),
        "nested": [SecretStr("key-A")],
    }
    assert probe.secret_digest(first) != probe.secret_digest(second)
    assert probe.secret_digest(first) == probe.secret_digest(
        {"nested": ["key-A"], "database": "synthetic-password-A"}
    )
    monkeypatch.setenv("AUTOJOBS_UNRECOGNIZED_OPTION", "synthetic-secret")
    before = probe.environment_digest()
    monkeypatch.setenv("AUTOJOBS_UNRECOGNIZED_OPTION", "changed-secret")
    assert probe.environment_digest() != before
    assert "synthetic" not in before


@pytest.mark.parametrize(
    "identifier", ["tasks", 'danger"; DROP TABLE users;--', "复合列"]
)
def test_identifier_is_quoted_as_a_single_identifier(identifier: str) -> None:
    assert (
        probe.quote_identifier(identifier) == '"' + identifier.replace('"', '""') + '"'
    )


@pytest.mark.parametrize("identifier", ["", "a\x00b", "a\nb", "a\x7fb"])
def test_identifier_rejects_ambiguous_characters(identifier: str) -> None:
    with pytest.raises(probe.ProbeError, match="INVALID_IDENTIFIER"):
        probe.quote_identifier(identifier)


def task_configuration(**overrides: object) -> dict:
    return {
        "python": r"C:\Python312\python.exe",
        "queue_timeout_seconds": 60,
        "timeout_seconds": 86400,
        "stop_grace_seconds": 10,
        "notify_success": True,
        "schedule_times": ["09:00", "18:00"],
        "schedule_enabled": True,
        **overrides,
    }


def task_record(**overrides: object) -> SimpleNamespace:
    return SimpleNamespace(
        name="升级合成任务",
        device_id="12345678-1234-1234-1234-123456789abc",
        configuration=task_configuration(**overrides),
        environment=None,
    )


def test_old_daily_configuration_validates_without_rewriting_unknown_keys() -> None:
    task = task_record(_custom_metadata={"synthetic": True})
    original = json.dumps(task.configuration, sort_keys=True)
    assert probe.validate_task_configuration(task) == 1
    assert json.dumps(task.configuration, sort_keys=True) == original
    assert "schedule_mode" not in task.configuration


@pytest.mark.parametrize(
    "overrides",
    [
        {"schedule_mode": "cron", "schedule_cron": "61 * * * *", "schedule_times": []},
        {"schedule_mode": "cron", "schedule_cron": "0 9 * * 1-5"},
        {"schedule_times": ["25:00"]},
        {"schedule_times": [], "schedule_enabled": True},
        {
            "parameters": [
                {"name": "input_file", "kind": "input_file", "value": "relative.csv"}
            ]
        },
    ],
)
def test_real_task_rules_reject_incompatible_configuration(overrides: dict) -> None:
    with pytest.raises((ValueError, probe.ProbeError)):
        probe.validate_task_configuration(task_record(**overrides))


def test_real_cron_and_legacy_prepared_environment_are_accepted() -> None:
    task = task_record(
        schedule_mode="cron", schedule_cron="0 9,14 * * 1-5", schedule_times=[]
    )
    task.environment = {
        "prepared_python": r"C:\Agent\state\environments\old\Scripts\python.exe"
    }
    assert probe.validate_task_configuration(task) == 0


def test_environment_invalid_prepared_path_is_blocked() -> None:
    task = task_record()
    task.environment = {"prepared_python": "relative\\python.exe"}
    with pytest.raises(probe.ProbeError, match="INVALID_PREPARED_PYTHON"):
        probe.validate_task_configuration(task)


def test_channel_uses_real_decryption_without_exposing_secret() -> None:
    key = Fernet.generate_key()
    payload = {
        "webhook": "https://oapi.dingtalk.com/robot/send?access_token=" + "A" * 32,
        "secret": "synthetic-signing-secret",
    }
    channel = SimpleNamespace(
        encrypted=Fernet(key).encrypt(json.dumps(payload).encode()).decode()
    )
    assert (
        probe.validate_channel(
            channel, SimpleNamespace(notification_key=SecretStr(key.decode()))
        )
        is None
    )
    with pytest.raises(ServiceError):
        probe.validate_channel(
            channel,
            SimpleNamespace(notification_key=SecretStr(Fernet.generate_key().decode())),
        )


def test_entrypoint_redacts_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*, validate: bool) -> dict:
        raise RuntimeError("postgresql://user:synthetic-secret@db/database")

    monkeypatch.setattr(probe, "snapshot", fail)
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        assert probe.main([]) == 1
    record = json.loads(output.getvalue())
    assert record == {"ok": False, "error": {"code": "PROBE_FAILED"}}
    assert "synthetic" not in output.getvalue()


def test_stdin_entrypoint_reports_missing_configuration_without_traceback() -> None:
    environment = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith("AUTOJOBS_")
    }
    completed = subprocess.run(
        [sys.executable, "-", "--validate"],
        input=(ROOT / "config/deploy/upgrade_probe.py").read_text("utf-8"),
        text=True,
        encoding="utf-8",
        capture_output=True,
        env=environment,
        timeout=15,
        check=False,
    )
    assert completed.returncode == 1
    assert json.loads(completed.stdout) == {
        "ok": False,
        "error": {"code": "PROBE_FAILED"},
    }
    assert completed.stderr == ""


def test_unknown_arguments_never_echo_sensitive_input(
    capsys: pytest.CaptureFixture,
) -> None:
    assert probe.main(["--password=synthetic-secret"]) == 1
    captured = capsys.readouterr()
    assert json.loads(captured.out) == {
        "ok": False,
        "error": {"code": "INVALID_ARGUMENTS"},
    }
    assert captured.err == ""


def test_snapshot_sets_read_only_and_repeatable_read_before_queries(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from autojobs.persistence import database

    statements: list[str] = []
    isolation: list[str] = []
    closed: list[bool] = []

    class Connection:
        def execution_options(self, *, isolation_level: str):
            isolation.append(isolation_level)
            return self

        def __enter__(self):
            return self

        def __exit__(self, *arguments):
            return None

        def begin(self):
            return contextlib.nullcontext()

        def exec_driver_sql(self, statement):
            statements.append(statement)

        def execute(self, statement, parameters=None):
            assert statements[:2] == [
                "SET TRANSACTION READ ONLY",
                "SET LOCAL TIME ZONE 'UTC'",
            ]
            sql = str(statement)
            if "current_database()" in sql:
                return SimpleNamespace(
                    one=lambda: ("autojobs", "autojobs", "autojobs-install:synthetic")
                )
            if "pg_class" in sql:
                return SimpleNamespace(all=list)
            if "alembic_version" in sql:
                return SimpleNamespace(scalars=lambda: ["0002_platform"])
            assert "state NOT IN" in sql
            return SimpleNamespace(scalar_one=lambda: 0)

    class Database:
        def __init__(self, settings):
            self.engine = SimpleNamespace(connect=Connection)

        def close(self):
            closed.append(True)

    for key in list(os.environ):
        if key.startswith("AUTOJOBS_"):
            monkeypatch.delenv(key)
    monkeypatch.setenv(
        "AUTOJOBS_DATABASE_URL",
        "postgresql+psycopg://u:synthetic-secret@invalid/autojobs",
    )
    monkeypatch.setattr(database, "Database", Database)
    result = probe.snapshot()
    assert result["ok"] is True and result["active_runs"] == 0
    assert isolation == ["REPEATABLE READ"] and closed == [True]
    assert "synthetic-secret" not in json.dumps(result)


def test_legacy_projection_preserves_unknown_columns_and_schema() -> None:
    seen: list[str] = []

    class Connection:
        def execute(self, statement, parameters=None):
            sql = str(statement)
            if "format_type(atttypid" in sql:
                return [
                    ("id", "text", True),
                    ("local_extra", "jsonb", False),
                    ("role", "character varying(16)", True),
                    ("is_active", "boolean", True),
                ]
            if "pg_index" in sql:
                return SimpleNamespace(scalars=lambda: ["id"])
            seen.append(sql)
            return contextlib.nullcontext(
                iter([('{"id":"a","local_extra":{"keep":true}}',)])
            )

    result = probe.table_snapshot(
        Connection(), "public", "users", 1, exclude=("role", "is_active")
    )
    assert 'SELECT "id","local_extra" FROM ONLY "public"."users"' in seen[0]
    assert result["schema_sha256"] == probe.secret_digest(
        {
            "columns": [["id", "text", True], ["local_extra", "jsonb", False]],
            "primary_key": ["id"],
        }
    )


def test_migration_snapshot_only_removes_known_changes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    full = {
        "revision": ["0005_external_api"],
        "tables": {
            "users": {"sha256": "member-unchanged"},
            "tasks": {"sha256": "owner-unchanged"},
            "runs": {"sha256": "new-runs"},
            "audit_events": {"sha256": "new-audit"},
            "api_tokens": {"count": 0},
            "mcp_tokens": {"sha256": "existing-valid-token"},
            "alembic_version": {"schema_sha256": "same"},
            "unknown_extension": {"sha256": "untouched"},
        },
        "sequences": {"runs_order_number_seq": "unchanged"},
        "settings_sha256": "preserved",
        "environment_sha256": "preserved",
    }

    def projected(connection, schema, table, oid, *, exclude=()):
        assert schema == "public"
        assert exclude == (
            ("api_token_id", "external_request_id") if table == "runs" else ("details",)
        )
        return {"sha256": "old-" + table}

    monkeypatch.setattr(probe, "table_snapshot", projected)
    legacy = probe.legacy_snapshot(
        None, full, [(1, "runs", "r"), (2, "audit_events", "r")]
    )
    assert legacy["revision"] == ["0004_account_ownership"]
    assert legacy["tables"]["runs"] == {"sha256": "old-runs"}
    assert legacy["tables"]["audit_events"] == {"sha256": "old-audit_events"}
    for name in ("users", "tasks", "mcp_tokens", "unknown_extension"):
        assert legacy["tables"][name] == full["tables"][name]
    assert legacy["sequences"] == full["sequences"]
    assert "api_tokens" not in legacy["tables"] and "api_tokens" in full["tables"]
    assert full["tables"]["runs"] == {"sha256": "new-runs"}
    assert legacy["tables"]["alembic_version"] == {
        "schema_sha256": "same",
        **probe.fingerprint_rows(iter([('{"version_num":"0004_account_ownership"}',)])),
    }


@pytest.mark.parametrize("changed", [False, True])
def test_migration_initial_blocks_any_added_data(changed: bool) -> None:
    class Connection:
        def execute(self, statement):
            sql = str(statement)
            assert "public.api_tokens" in sql and "public.runs" in sql
            assert "api_token_id IS NOT NULL OR external_request_id IS NOT NULL" in sql
            assert "public.audit_events WHERE details IS NOT NULL" in sql
            assert "mcp_tokens" not in sql and "users" not in sql
            return SimpleNamespace(scalar_one=lambda: changed)

    assert probe.migration_initial(Connection(), ["0005_external_api"]) is (not changed)


@pytest.mark.parametrize(
    "revision",
    ["0002_platform", "0003_mcp_tokens", "0004_account_ownership", "unknown"],
)
def test_migration_initial_rejects_other_revisions(revision: str) -> None:
    with pytest.raises(probe.ProbeError, match="UNSUPPORTED_MIGRATION_REVISION"):
        probe.migration_initial(None, [revision])


def test_settings_normalization_ignores_only_new_api_defaults(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    previous = {
        "database_url": SecretStr("synthetic-url"),
        "heartbeat_interval_seconds": 15,
        "future_extension": {"preserved": True},
    }
    target = {**previous, "api_rate_limit_per_minute": 120, "api_max_pending_runs": 20}
    old_settings = SimpleNamespace(model_dump=lambda: previous)
    new_settings = SimpleNamespace(model_dump=lambda: target)
    assert probe.settings_digest(old_settings) == probe.settings_digest(new_settings)
    assert probe.api_settings_digest(old_settings) is None
    original_api = probe.api_settings_digest(new_settings)
    target["api_rate_limit_per_minute"] = 240
    assert probe.settings_digest(old_settings) == probe.settings_digest(new_settings)
    assert probe.api_settings_digest(new_settings) != original_api
    target["future_extension"] = {"preserved": False}
    assert probe.settings_digest(old_settings) != probe.settings_digest(new_settings)
    before = probe.environment_digest()
    monkeypatch.setenv("AUTOJOBS_API_RATE_LIMIT_PER_MINUTE", "300")
    assert before != probe.environment_digest()


@pytest.mark.parametrize(
    "missing", ["api_tokens", "runs", "audit_events", "alembic_version"]
)
def test_projection_rejects_missing_migration_table(missing: str) -> None:
    tables = {
        name: {}
        for name in ("api_tokens", "runs", "audit_events", "alembic_version")
        if name != missing
    }
    with pytest.raises(probe.ProbeError, match="MIGRATION_TABLE_MISSING"):
        probe.legacy_snapshot(
            None, {"revision": ["0005_external_api"], "tables": tables}, []
        )
