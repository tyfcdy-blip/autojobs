"""默认只读的升级探针；仅显式--migrate在身份校验后执行迁移，输出仅含摘要。"""

from __future__ import annotations

import hashlib
import json
import os
import sys
from collections.abc import Iterable, Mapping
from pathlib import PureWindowsPath
from typing import Any


class ProbeError(ValueError):
    """消息仅允许由本模块固定错误码构造。"""


def quote_identifier(identifier: str) -> str:
    if not identifier or any(
        ord(character) < 32 or ord(character) == 127 for character in identifier
    ):
        raise ProbeError("INVALID_IDENTIFIER")
    return '"' + identifier.replace('"', '""') + '"'


def secret_digest(value: Any) -> str:
    from pydantic import SecretBytes, SecretStr

    def unwrap(entry: Any) -> Any:
        if isinstance(entry, SecretStr):
            return entry.get_secret_value()
        if isinstance(entry, (SecretBytes, bytes)):
            raw = entry.get_secret_value() if isinstance(entry, SecretBytes) else entry
            return {"bytes_hex": raw.hex()}
        if isinstance(entry, Mapping):
            return {key: unwrap(content) for key, content in entry.items()}
        if isinstance(entry, (list, tuple)):
            return [unwrap(content) for content in entry]
        return entry

    payload = json.dumps(
        unwrap(value),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=False,
        allow_nan=False,
    ).encode("utf-8")
    return hashlib.sha256(payload).hexdigest()


def environment_digest() -> str:
    return secret_digest(
        {key: value for key, value in os.environ.items() if key.startswith("AUTOJOBS_")}
    )


# 仅这两个2.1新增Settings默认值不属于旧镜像的配置合同；环境原文摘要仍完整保护。
API_SETTING_FIELDS = frozenset({"api_rate_limit_per_minute", "api_max_pending_runs"})


def settings_digest(settings: Any) -> str:
    return secret_digest(
        {
            key: value
            for key, value in settings.model_dump().items()
            if key not in API_SETTING_FIELDS
        }
    )


def api_settings_digest(settings: Any) -> str | None:
    values = {
        key: value
        for key, value in settings.model_dump().items()
        if key in API_SETTING_FIELDS
    }
    return secret_digest(values) if values else None


def fingerprint_rows(rows: Iterable[Any]) -> dict[str, Any]:
    checksum = hashlib.sha256()
    count = 0
    for row in rows:
        content = row[0].encode("utf-8")
        # 长度分帧避免相邻行的拼接歧义；游标按主键排序并流式读取。
        checksum.update(len(content).to_bytes(8, "big"))
        checksum.update(content)
        count += 1
    return {"count": count, "sha256": checksum.hexdigest()}


def table_snapshot(
    connection: Any,
    schema: str,
    table: str,
    oid: int,
    *,
    exclude: tuple[str, ...] = (),
) -> dict[str, Any]:
    from sqlalchemy import text

    columns = [
        list(row)
        for row in connection.execute(
            text("""
        SELECT attname, pg_catalog.format_type(atttypid, atttypmod), attnotnull
        FROM pg_catalog.pg_attribute
        WHERE attrelid=:oid AND attnum>0 AND NOT attisdropped ORDER BY attnum
    """),
            {"oid": oid},
        )
    ]
    columns = [column for column in columns if column[0] not in exclude]
    if not columns:
        raise ProbeError("EMPTY_TABLE_PROJECTION")
    primary = list(
        connection.execute(
            text("""
        SELECT a.attname FROM pg_catalog.pg_index AS i
        CROSS JOIN LATERAL unnest(i.indkey) WITH ORDINALITY AS k(attnum, position)
        JOIN pg_catalog.pg_attribute AS a ON a.attrelid=i.indrelid AND a.attnum=k.attnum
        WHERE i.indrelid=:oid AND i.indisprimary ORDER BY k.position
    """),
            {"oid": oid},
        ).scalars()
    )
    qualified = quote_identifier(schema) + "." + quote_identifier(table)
    order = (
        ",".join(quote_identifier(name) for name in primary)
        if primary
        else 'row_to_json(t)::text COLLATE "C"'
    )
    # ONLY避免把继承/分区子表记录重复计入父表；各实际表仍单独枚举。
    if exclude:
        # 仅剔除已知迁移新增列；未知的现场扩展列仍逐字参与比较。
        projection = ",".join(quote_identifier(column[0]) for column in columns)
        source = f"(SELECT {projection} FROM ONLY {qualified})"
    else:
        source = f"ONLY {qualified}"
    statement = text(f"SELECT row_to_json(t)::text FROM {source} AS t ORDER BY {order}")
    # 单个任务包可达20MiB，bytea转JSON约翻倍；一次只拉取一行，避免批量预取撑满内存。
    with connection.execute(statement.execution_options(yield_per=1)) as rows:
        result = fingerprint_rows(rows)
    result["schema_sha256"] = secret_digest(
        {"columns": columns, "primary_key": primary}
    )
    return result


def sequence_snapshot(connection: Any, schema: str, name: str, oid: int) -> str:
    from sqlalchemy import text

    configuration = connection.execute(
        text("""
            SELECT pg_catalog.format_type(seqtypid, NULL), seqstart, seqincrement,
                   seqmin, seqmax, seqcache, seqcycle
            FROM pg_catalog.pg_sequence WHERE seqrelid=:oid
        """),
        {"oid": oid},
    ).one()
    qualified = quote_identifier(schema) + "." + quote_identifier(name)
    state = connection.execute(
        text("SELECT last_value,is_called FROM " + qualified)
    ).one()
    # 序列不是MVCC快照；调用方必须先冻结写入，再核对配置及当前位置。
    return secret_digest({"configuration": list(configuration), "state": list(state)})


def validate_task_configuration(task: Any) -> int:
    from autojobs.api.operation_models import TaskInput
    from autojobs.services.schedules import validate_schedule
    from autojobs.services.task_environments import bound_python

    configuration = task.configuration
    if not isinstance(configuration, dict):
        raise ProbeError("INVALID_TASK_CONFIGURATION")
    public = {
        name: value
        for name, value in configuration.items()
        if name in TaskInput.model_fields
    }
    public.update(name=task.name, device_id=task.device_id)
    checked = TaskInput.model_validate(public)
    validate_schedule(checked.model_dump())
    # 仅读取现有绑定，不以新默认值重写旧环境或未知JSON元数据。
    if task.environment is not None and not isinstance(task.environment, dict):
        raise ProbeError("INVALID_TASK_ENVIRONMENT")
    prepared = (task.environment or {}).get("prepared_python")
    if prepared is not None and (
        not isinstance(prepared, str)
        or "\x00" in prepared
        or not PureWindowsPath(prepared).is_absolute()
        or PureWindowsPath(prepared).name.lower() != "python.exe"
    ):
        raise ProbeError("INVALID_PREPARED_PYTHON")
    bound_python(task.environment, task.device_id, checked.python)
    return len(set(configuration) - TaskInput.model_fields.keys())


def validate_channel(channel: Any, settings: Any) -> None:
    from autojobs.services.notifications import decode, validate_webhook

    decoded = decode(channel, settings)
    if not isinstance(decoded, dict) or not isinstance(decoded.get("webhook"), str):
        raise ProbeError("INVALID_NOTIFICATION_CONFIGURATION")
    validate_webhook(decoded["webhook"])
    if "secret" in decoded and not isinstance(decoded["secret"], str):
        raise ProbeError("INVALID_NOTIFICATION_CONFIGURATION")


def validate_records(connection: Any, settings: Any) -> dict[str, int]:
    from alembic.script import ScriptDirectory
    from autojobs.migration import migration_config
    from autojobs.persistence.models import Device
    from autojobs.persistence.operations import NotificationChannel, Task, TaskVersion
    from autojobs.services.tasks import task_view
    from sqlalchemy import select, text
    from sqlalchemy.orm import Session

    revisions = list(
        connection.execute(
            text("SELECT version_num FROM public.alembic_version ORDER BY version_num")
        ).scalars()
    )
    if revisions != sorted(
        ScriptDirectory.from_config(migration_config(settings)).get_heads()
    ):
        raise ProbeError("SCHEMA_REVISION_MISMATCH")
    counts = {"tasks": 0, "channels": 0, "unknown_task_fields": 0}
    with Session(bind=connection, autoflush=False, expire_on_commit=False) as session:
        for task in session.scalars(select(Task).execution_options(yield_per=100)):
            counts["unknown_task_fields"] += validate_task_configuration(task)
            if session.get(Device, task.device_id) is None:
                raise ProbeError("TASK_DEVICE_MISSING")
            if task.current_version_id:
                version = session.get(TaskVersion, task.current_version_id)
                if version is None or version.task_id != task.id:
                    raise ProbeError("TASK_VERSION_MISMATCH")
            if (
                task.configuration.get("schedule_enabled")
                and not task.current_version_id
            ):
                raise ProbeError("SCHEDULE_VERSION_MISSING")
            task_view(session, task)
            counts["tasks"] += 1
        for channel in session.scalars(
            select(NotificationChannel).execution_options(yield_per=100)
        ):
            validate_channel(channel, settings)
            counts["channels"] += 1
        if session.new or session.dirty or session.deleted:
            raise ProbeError("VALIDATION_ATTEMPTED_WRITE")
    return counts


def migration_initial(connection: Any, revisions: list[str]) -> bool:
    """只校验本轮API新增状态，不限制原成员账号、任务归属或MCP令牌。"""
    from sqlalchemy import text

    if revisions != ["0005_external_api"]:
        raise ProbeError("UNSUPPORTED_MIGRATION_REVISION")
    changed = connection.execute(
        text("""
        SELECT EXISTS(SELECT 1 FROM public.api_tokens)
          OR EXISTS(SELECT 1 FROM public.runs
                    WHERE api_token_id IS NOT NULL OR external_request_id IS NOT NULL)
          OR EXISTS(SELECT 1 FROM public.audit_events WHERE details IS NOT NULL)
    """)
    ).scalar_one()
    return not changed


def legacy_snapshot(
    connection: Any, result: dict[str, Any], relations: list[Any]
) -> dict[str, Any]:
    """投影到0004的全部旧列；未知扩展列、原MCP和账号权限仍逐字核对。"""
    if result["revision"] != ["0005_external_api"]:
        raise ProbeError("UNSUPPORTED_MIGRATION_REVISION")
    tables = dict(result["tables"])
    required = {"api_tokens", "runs", "audit_events", "alembic_version"}
    if not required <= tables.keys():
        raise ProbeError("MIGRATION_TABLE_MISSING")
    del tables["api_tokens"]
    projections = {
        "runs": ("api_token_id", "external_request_id"),
        "audit_events": ("details",),
    }
    for oid, name, kind in relations:
        if kind != "S" and name in projections:
            tables[name] = table_snapshot(
                connection, "public", name, oid, exclude=projections[name]
            )
    # 不忽略alembic表结构，仅将唯一受支持的版本行映射为迁移前内容。
    revision_table = dict(tables["alembic_version"])
    revision_table.update(
        fingerprint_rows(iter([('{"version_num":"0004_account_ownership"}',)]))
    )
    tables["alembic_version"] = revision_table
    return {**result, "revision": ["0004_account_ownership"], "tables": tables}


def snapshot(*, validate: bool = False) -> dict[str, Any]:
    from autojobs.persistence.database import Database
    from autojobs.services.runs import TERMINAL
    from autojobs.settings import Settings
    from sqlalchemy import bindparam, text

    settings = Settings()
    if settings.database_schema != "public":
        raise ProbeError("UNSUPPORTED_SCHEMA")
    database = Database(settings)
    try:
        with (
            database.engine.connect().execution_options(
                isolation_level="REPEATABLE READ"
            ) as connection,
            connection.begin(),
        ):
            connection.exec_driver_sql("SET TRANSACTION READ ONLY")
            connection.exec_driver_sql("SET LOCAL TIME ZONE 'UTC'")
            identity = connection.execute(
                text("""
                    SELECT current_database(), current_user,
                           shobj_description(oid, 'pg_database')
                    FROM pg_catalog.pg_database WHERE datname=current_database()
                """)
            ).one()
            relations = connection.execute(
                text("""
                    SELECT c.oid, c.relname, c.relkind FROM pg_catalog.pg_class AS c
                    JOIN pg_catalog.pg_namespace AS n ON n.oid=c.relnamespace
                    WHERE n.nspname=:schema AND c.relkind IN ('r','p','S')
                    ORDER BY c.relname COLLATE "C"
                """),
                {"schema": "public"},
            ).all()
            tables, sequences = {}, {}
            for oid, name, kind in relations:
                if kind == "S":
                    sequences[name] = sequence_snapshot(connection, "public", name, oid)
                else:
                    tables[name] = table_snapshot(connection, "public", name, oid)
            revisions = list(
                connection.execute(
                    text(
                        "SELECT version_num FROM public.alembic_version ORDER BY version_num"
                    )
                ).scalars()
            )
            active = connection.execute(
                text(
                    "SELECT count(*) FROM public.runs WHERE state NOT IN :terminal"
                ).bindparams(bindparam("terminal", expanding=True)),
                {"terminal": TERMINAL},
            ).scalar_one()
            result = {
                "ok": True,
                "snapshot_version": 1,
                "identity": {
                    "database": identity[0],
                    "user": identity[1],
                    "comment": identity[2],
                    "schema": "public",
                },
                "revision": revisions,
                "tables": tables,
                "sequences": sequences,
                "active_runs": active,
                "settings_sha256": settings_digest(settings),
                "environment_sha256": environment_digest(),
            }
            if revisions == ["0005_external_api"]:
                result["legacy_snapshot"] = legacy_snapshot(
                    connection, result, relations
                )
                result["migration_initial"] = migration_initial(connection, revisions)
            api_policy = api_settings_digest(settings)
            if api_policy is not None:
                result["api_settings_sha256"] = api_policy
            if validate:
                result["validation"] = validate_records(connection, settings)
            return result
    finally:
        database.close()


def guarded_migrate(expected: dict[str, Any]) -> dict[str, Any]:
    """同一设置、数据库连接及事务内先确认目标，再执行固定迁移链。"""
    from alembic import command
    from alembic.script import ScriptDirectory
    from autojobs.migration import migration_config
    from autojobs.persistence.database import Database
    from autojobs.settings import Settings
    from sqlalchemy import text

    if not isinstance(expected, dict) or set(expected) != {
        "identity",
        "settings_sha256",
        "environment_sha256",
    }:
        raise ProbeError("MIGRATION_EXPECTATION_INVALID")
    settings = Settings()
    if (
        settings.database_schema != "public"
        or settings_digest(settings) != expected["settings_sha256"]
        or environment_digest() != expected["environment_sha256"]
    ):
        raise ProbeError("MIGRATION_SETTINGS_CHANGED")
    configuration = migration_config(settings)
    target = "0005_external_api"
    if ScriptDirectory.from_config(configuration).get_heads() != [target]:
        raise ProbeError("MIGRATION_TARGET_MISMATCH")
    database = Database(settings)
    try:
        with database.engine.begin() as connection:
            actual = connection.execute(
                text("""
                SELECT current_database(), current_user,
                       shobj_description(oid, 'pg_database')
                FROM pg_catalog.pg_database WHERE datname=current_database()
            """)
            ).one()
            if {
                "database": actual[0],
                "user": actual[1],
                "comment": actual[2],
                "schema": settings.database_schema,
            } != expected["identity"]:
                raise ProbeError("MIGRATION_IDENTITY_MISMATCH")
            revisions = list(
                connection.execute(
                    text(
                        "SELECT version_num FROM public.alembic_version ORDER BY version_num"
                    )
                ).scalars()
            )
            if revisions not in (["0004_account_ownership"], [target]):
                raise ProbeError("MIGRATION_SOURCE_MISMATCH")
            configuration.attributes["connection"] = connection
            command.upgrade(configuration, target)
    finally:
        database.close()
    return {"ok": True, "revision": [target]}


def main(arguments: list[str] | None = None) -> int:
    arguments = sys.argv[1:] if arguments is None else arguments
    migrating = len(arguments) == 2 and arguments[0] == "--migrate"
    if arguments not in ([], ["--validate"]) and not migrating:
        print(json.dumps({"ok": False, "error": {"code": "INVALID_ARGUMENTS"}}))
        return 1
    try:
        record = (
            guarded_migrate(json.loads(arguments[1]))
            if migrating
            else snapshot(validate=arguments == ["--validate"])
        )
    except ProbeError as error:
        print(json.dumps({"ok": False, "error": {"code": str(error)}}))
        return 1
    except Exception:  # noqa: BLE001 — CLI最外层保密边界，未知异常也必须脱敏并以非零退出。
        # 应用/数据库异常可能包含连接串、密钥或业务字段，不转发异常文本或traceback。
        print(json.dumps({"ok": False, "error": {"code": "PROBE_FAILED"}}))
        return 1
    print(json.dumps(record, sort_keys=True, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
