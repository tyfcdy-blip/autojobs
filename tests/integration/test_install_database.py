"""仅模拟 Docker/psql 边界；独立库归属、断点和错误保护使用真实模块逻辑。"""

from __future__ import annotations

import base64
import hashlib
import hmac
import importlib.util
import json
import subprocess
from pathlib import Path
from typing import Any

import pytest

MODULE = Path(__file__).resolve().parents[2] / "config/deploy/install_database.py"
spec = importlib.util.spec_from_file_location("database_installer_test", MODULE)
assert spec and spec.loader
database = importlib.util.module_from_spec(spec)
spec.loader.exec_module(database)

INSTALL_ID = "a" * 32
PASSWORD = "b" * 64
MARKER = "autojobs-install:" + INSTALL_ID
ADMIN_PASSWORD = "synthetic-admin-secret"


def owned_role() -> dict[str, Any]:
    return {
        "name": "autojobs",
        "marker": MARKER,
        "superuser": False,
        "createdb": False,
        "createrole": False,
        "replication": False,
        "bypassrls": False,
        "login": True,
        "inherit": False,
        "memberships": 0,
    }


def owned_database() -> dict[str, Any]:
    return {
        "name": "autojobs",
        "owner": "autojobs",
        "marker": MARKER,
        "allow_connections": True,
        "public_access": False,
    }


class DockerBoundary:
    def __init__(self) -> None:
        self.inventory: dict[str, Any] = {"role": None, "database": None}
        self.calls: list[dict[str, Any]] = []
        self.fail_sql_prefix: str | None = None

    def __call__(
        self,
        arguments: list[str],
        *,
        input_text: str | None = None,
        env: dict[str, str] | None = None,
        timeout: int = 120,
    ) -> str:
        self.calls.append(
            {"arguments": arguments, "sql": input_text, "env": env, "timeout": timeout}
        )
        assert PASSWORD not in " ".join(arguments)
        assert ADMIN_PASSWORD not in " ".join(arguments)
        if input_text is None:
            return "postgres"
        if self.fail_sql_prefix and input_text.startswith(self.fail_sql_prefix):
            raise RuntimeError("sensitive raw output: " + ADMIN_PASSWORD)
        if input_text == database.INVENTORY_SQL:
            return json.dumps(self.inventory)
        if input_text.startswith("BEGIN;"):
            assert "CREATE ROLE autojobs" in input_text
            assert "COMMENT ON ROLE autojobs" in input_text
            assert "COMMIT;" in input_text
            assert self.inventory["role"] is None
            self.inventory["role"] = owned_role()
        elif input_text.startswith("CREATE DATABASE autojobs OWNER autojobs;"):
            assert self.inventory["database"] is None
            self.inventory["database"] = dict(owned_database(), marker=None, public_access=True)
        elif input_text.startswith("COMMENT ON DATABASE autojobs"):
            self.inventory["database"]["marker"] = MARKER
        elif input_text == "REVOKE ALL ON DATABASE autojobs FROM PUBLIC;\n":
            self.inventory["database"]["public_access"] = False
        else:
            raise AssertionError("unexpected database mutation")
        return ""

    @property
    def writes(self) -> list[str]:
        return [
            call["sql"]
            for call in self.calls
            if call["sql"] is not None and call["sql"] != database.INVENTORY_SQL
        ]


def prepare(
    boundary: DockerBoundary, stages: list[str] | None = None, **overrides: Any
) -> dict[str, Any]:
    options = dict(
        container="validation-postgres",
        admin_user="postgres",
        password=PASSWORD,
        installation_id=INSTALL_ID,
        checkpoint=(stages if stages is not None else []).append,
        admin_password=ADMIN_PASSWORD,
    )
    options.update(overrides)
    return database.ensure_database(boundary, **options)


def test_fresh_database_and_retry_only_affect_owned_objects() -> None:
    boundary, stages = DockerBoundary(), []
    result = prepare(boundary, stages)
    assert result == {"role": owned_role(), "database": owned_database()}
    assert stages == ["role_ready", "database_ready", "database_secured"]
    assert len(boundary.writes) == 4
    first_calls = len(boundary.calls)
    assert prepare(boundary) == result
    assert all(call["sql"] == database.INVENTORY_SQL for call in boundary.calls[first_calls:])
    assert not any("DROP " in sql or "ALTER ROLE" in sql for sql in boundary.writes)


def test_credentials_not_in_arguments_or_plaintext_sql() -> None:
    boundary = DockerBoundary()
    prepare(boundary)
    for call in boundary.calls:
        assert PASSWORD not in (call["sql"] or "")
        assert ADMIN_PASSWORD not in (call["sql"] or "")
        assert call["env"] == {"PGPASSWORD": ADMIN_PASSWORD}
        assert call["timeout"] == 30
        arguments = call["arguments"]
        assert "PGPASSWORD" in arguments and "ON_ERROR_STOP=1" in arguments
        assert all(flag in arguments for flag in ("-X", "-w", "-i"))
        assert arguments[arguments.index("-h") + 1] == "/var/run/postgresql"


def test_scram_verifier_matches_password_without_plaintext() -> None:
    verifier = database._scram_verifier(PASSWORD)
    algorithm, parameters, keys = verifier.split("$")
    rounds, salt = parameters.split(":")
    stored, server = keys.split(":")
    salted = hashlib.pbkdf2_hmac("sha256", PASSWORD.encode(), base64.b64decode(salt), int(rounds))
    assert algorithm == "SCRAM-SHA-256" and int(rounds) == 4096
    assert (
        base64.b64decode(stored)
        == hashlib.sha256(hmac.digest(salted, b"Client Key", "sha256")).digest()
    )
    assert base64.b64decode(server) == hmac.digest(salted, b"Server Key", "sha256")
    assert database._scram_verifier(PASSWORD) != verifier


@pytest.mark.parametrize("kind", ["role", "database"])
@pytest.mark.parametrize("marker", [None, "autojobs-install:" + "c" * 32, "business-owned"])
def test_unknown_existing_object_never_modified(kind: str, marker: str | None) -> None:
    boundary = DockerBoundary()
    boundary.inventory = {"role": owned_role(), "database": owned_database()}
    boundary.inventory[kind]["marker"] = marker
    with pytest.raises(database.DatabaseInstallError, match="拒绝"):
        prepare(boundary)
    assert boundary.writes == []


@pytest.mark.parametrize(
    "field,value",
    [
        ("superuser", True),
        ("createdb", True),
        ("createrole", True),
        ("replication", True),
        ("bypassrls", True),
        ("inherit", True),
        ("login", False),
        ("memberships", 1),
    ],
)
def test_changed_role_permissions_are_not_repaired(field: str, value: Any) -> None:
    boundary = DockerBoundary()
    boundary.inventory["role"] = dict(owned_role(), **{field: value})
    with pytest.raises(database.DatabaseInstallError, match="权限已变化"):
        prepare(boundary)
    assert boundary.writes == []


@pytest.mark.parametrize("field,value", [("owner", "business_owner"), ("allow_connections", False)])
def test_changed_database_ownership_or_state_is_refused(field: str, value: Any) -> None:
    boundary = DockerBoundary()
    boundary.inventory = {
        "role": owned_role(),
        "database": dict(owned_database(), **{field: value}),
    }
    with pytest.raises(database.DatabaseInstallError, match="所有者或连接状态"):
        prepare(boundary)
    assert boundary.writes == []


def test_database_without_role_is_refused() -> None:
    boundary = DockerBoundary()
    boundary.inventory["database"] = owned_database()
    with pytest.raises(database.DatabaseInstallError, match="拒绝继续"):
        prepare(boundary)
    assert boundary.writes == []


def test_checkpoint_failure_keeps_role_and_retry_resumes_safely() -> None:
    boundary = DockerBoundary()

    def fail_checkpoint(stage: str) -> None:
        raise OSError("synthetic state write failure")

    with pytest.raises(OSError, match="state write"):
        prepare(boundary, checkpoint=fail_checkpoint)
    assert boundary.inventory["role"] == owned_role()
    assert boundary.inventory["database"] is None
    prepare(boundary)
    assert sum(sql.startswith("BEGIN;") for sql in boundary.writes) == 1


def test_comment_failure_leaves_unmarked_database_and_blocks_retry() -> None:
    boundary = DockerBoundary()
    boundary.fail_sql_prefix = "COMMENT ON DATABASE"
    with pytest.raises(database.DatabaseInstallError, match="已保留") as error:
        prepare(boundary)
    assert ADMIN_PASSWORD not in str(error.value)
    assert boundary.inventory["database"]["marker"] is None
    first_writes = list(boundary.writes)
    boundary.fail_sql_prefix = None
    with pytest.raises(database.DatabaseInstallError, match="拒绝自动认领"):
        prepare(boundary)
    assert boundary.writes == first_writes


@pytest.mark.parametrize(
    "values",
    [
        {"installation_id": "../host"},
        {"installation_id": "a" * 31},
        {"password": "b" * 63},
        {"password": "'OR TRUE--"},
        {"container": "--privileged"},
        {"container": "container;echo"},
        {"admin_user": "--help"},
        {"admin_user": "postgres\nsecret"},
        {"admin_password": "secret\x00"},
    ],
)
def test_invalid_input_prevents_external_commands(values: dict[str, Any]) -> None:
    boundary = DockerBoundary()
    with pytest.raises(database.DatabaseInstallError):
        prepare(boundary, **values)
    assert boundary.calls == []


@pytest.mark.parametrize(
    "output",
    [
        "invalid-json",
        "[]",
        "{}",
        '{"role": [], "database": null}',
        '{"role": null,"database":{"name":"autojobs"}}',
    ],
)
def test_invalid_inventory_is_not_accepted(output: str) -> None:
    def malformed(*args: Any, **kwargs: Any) -> str:
        return output

    with pytest.raises(database.DatabaseInstallError, match="无效"):
        database.inspect_database(malformed, "database", "postgres")


@pytest.mark.parametrize(
    "failure",
    [
        OSError("synthetic-secret"),
        RuntimeError("synthetic-secret"),
        subprocess.TimeoutExpired("synthetic-secret", 1),
    ],
)
def test_external_failure_is_sanitized(failure: Exception) -> None:
    def fail(*args: Any, **kwargs: Any) -> str:
        raise failure

    with pytest.raises(database.DatabaseInstallError) as error:
        database.inspect_database(fail, "database", "postgres")
    assert "synthetic-secret" not in str(error.value)


def test_default_admin_discovery_reads_only_username() -> None:
    boundary = DockerBoundary()
    assert database.default_admin_user(boundary, "validation-postgres") == "postgres"
    assert boundary.calls[0]["arguments"][-1] == 'printf "%s" "${POSTGRES_USER:-postgres}"'
    assert boundary.calls[0]["timeout"] == 15


def test_empty_admin_password_does_not_inherit_host_secret() -> None:
    boundary = DockerBoundary()
    database.inspect_database(boundary, "database", "postgres")
    assert boundary.calls[0]["env"] == {"PGPASSWORD": ""}
