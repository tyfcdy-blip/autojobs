"""只准备本次安装拥有的独立库；不覆盖、删除或修复未知数据库。"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import re
import subprocess
from collections.abc import Callable
from typing import Any, Protocol


class DatabaseInstallError(RuntimeError):
    """可直接展示的脱敏数据库安装错误。"""


class Runner(Protocol):
    def __call__(
        self,
        arguments: list[str],
        *,
        input_text: str | None = None,
        env: dict[str, str] | None = None,
        timeout: int = 120,
    ) -> str: ...


INVENTORY_SQL = """
SELECT json_build_object(
  'role', (SELECT json_build_object(
    'name', rolname, 'marker', shobj_description(oid, 'pg_authid'),
    'superuser', rolsuper, 'createdb', rolcreatedb, 'createrole', rolcreaterole,
    'replication', rolreplication, 'bypassrls', rolbypassrls,
    'login', rolcanlogin, 'inherit', rolinherit,
    'memberships', (SELECT count(*) FROM pg_auth_members WHERE member = r.oid)
  ) FROM pg_roles r WHERE rolname = 'autojobs'),
  'database', (SELECT json_build_object(
    'name', datname, 'owner', pg_get_userbyid(datdba),
    'marker', shobj_description(oid, 'pg_database'), 'allow_connections', datallowconn,
    'public_access', EXISTS (
      SELECT 1 FROM aclexplode(COALESCE(datacl, acldefault('d', datdba)))
      WHERE grantee = 0
    )
  ) FROM pg_database WHERE datname = 'autojobs')
);
"""


def _validate_connection(container: str, admin_user: str) -> None:
    if not isinstance(container, str) or not re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", container
    ):
        raise DatabaseInstallError("数据库容器名称格式无效。")
    if not isinstance(admin_user, str) or not re.fullmatch(
        r"[A-Za-z_][A-Za-z0-9_]{0,62}", admin_user
    ):
        raise DatabaseInstallError("数据库管理用户名格式无效。")


def default_admin_user(run: Runner, container: str) -> str:
    """只读取管理用户名，不读取或回显容器的完整环境。"""
    _validate_connection(container, "postgres")
    try:
        username = run(
            ["docker", "exec", container, "sh", "-c", 'printf "%s" "${POSTGRES_USER:-postgres}"'],
            timeout=15,
        ).strip()
    except (OSError, RuntimeError, subprocess.SubprocessError):
        raise DatabaseInstallError("无法读取数据库管理用户名，请检查数据库容器状态。") from None
    _validate_connection(container, username)
    return username


def _sql(
    run: Runner,
    container: str,
    admin_user: str,
    sql: str,
    admin_password: str | None,
) -> str:
    _validate_connection(container, admin_user)
    if admin_password is not None and (
        not isinstance(admin_password, str) or "\x00" in admin_password
    ):
        raise DatabaseInstallError("数据库管理员密码格式无效。")
    arguments = [
        "docker",
        "exec",
        "-i",
        "-e",
        "PGPASSWORD",
        "-e",
        "PGOPTIONS=-c statement_timeout=15000 -c lock_timeout=5000",
        container,
        "psql",
        "-X",
        "-w",
        "-q",
        "-A",
        "-t",
        "-h",
        "/var/run/postgresql",
        "-p",
        "5432",
        "-U",
        admin_user,
        "-d",
        "postgres",
        "-v",
        "ON_ERROR_STOP=1",
    ]
    try:
        return run(arguments, input_text=sql, env={"PGPASSWORD": admin_password or ""}, timeout=30)
    except (OSError, RuntimeError, subprocess.SubprocessError):
        # 不拼接原始异常；psql 错误可能带 SQL 或凭据。
        raise DatabaseInstallError(
            "数据库管理命令失败或超时；已保留现有对象，请检查管理连接和安装状态。"
        ) from None


def inspect_database(
    run: Runner,
    container: str,
    admin_user: str,
    admin_password: str | None = None,
) -> dict[str, Any]:
    """返回只读占用/归属信息，不读取密码散列或其他库的业务数据。"""
    try:
        inventory = json.loads(_sql(run, container, admin_user, INVENTORY_SQL, admin_password))
    except (json.JSONDecodeError, TypeError):
        raise DatabaseInstallError("数据库检查结果格式无效；未进行写操作。") from None
    if not isinstance(inventory, dict) or set(inventory) != {"role", "database"}:
        raise DatabaseInstallError("数据库检查结果字段无效；未进行写操作。")
    for kind, boolean_fields in (
        (
            "role",
            ("superuser", "createdb", "createrole", "replication", "bypassrls", "login", "inherit"),
        ),
        ("database", ("allow_connections", "public_access")),
    ):
        record = inventory[kind]
        if record is None:
            continue
        if not isinstance(record, dict) or record.get("name") != "autojobs":
            raise DatabaseInstallError("数据库对象检查结果无效；未进行写操作。")
        if any(not isinstance(record.get(field), bool) for field in boolean_fields):
            raise DatabaseInstallError("数据库权限检查结果无效；未进行写操作。")
        if record.get("marker") is not None and not isinstance(record["marker"], str):
            raise DatabaseInstallError("数据库归属检查结果无效；未进行写操作。")
        if kind == "role" and (
            type(record.get("memberships")) is not int or record["memberships"] < 0
        ):
            raise DatabaseInstallError("数据库角色成员检查结果无效；未进行写操作。")
        if kind == "database" and not isinstance(record.get("owner"), str):
            raise DatabaseInstallError("数据库所有者检查结果无效；未进行写操作。")
    return inventory


def _check_ownership(inventory: dict[str, Any], marker: str) -> None:
    role, database = inventory["role"], inventory["database"]
    if role is not None:
        if role["marker"] != marker:
            raise DatabaseInstallError("autojobs 角色已存在且不属于本次安装；拒绝覆盖。")
        if (
            any(
                role[field]
                for field in (
                    "superuser",
                    "createdb",
                    "createrole",
                    "replication",
                    "bypassrls",
                    "inherit",
                )
            )
            or not role["login"]
            or role["memberships"] != 0
        ):
            raise DatabaseInstallError("本次安装的角色权限已变化；拒绝自动修改，请先核查。")
    if database is not None:
        if database["marker"] != marker:
            raise DatabaseInstallError(
                "autojobs 数据库已存在但归属标记不匹配；拒绝自动认领。"
                "若建库后中断，请由管理员核对空库、所有者和安装标识后恢复标记；不要删除或覆盖。"
            )
        if role is None or database["owner"] != "autojobs" or not database["allow_connections"]:
            raise DatabaseInstallError("本次安装的数据库所有者或连接状态已变化；拒绝继续。")


def _scram_verifier(password: str) -> str:
    """按 PostgreSQL SCRAM-SHA-256 格式提交散列，避免 SQL 含明文密码。"""
    salt = os.urandom(16)
    salted = hashlib.pbkdf2_hmac("sha256", password.encode("ascii"), salt, 4096)
    client_key = hmac.digest(salted, b"Client Key", "sha256")
    stored_key = hashlib.sha256(client_key).digest()
    server_key = hmac.digest(salted, b"Server Key", "sha256")

    def encode(value: bytes) -> str:
        return base64.b64encode(value).decode("ascii")

    return f"SCRAM-SHA-256$4096:{encode(salt)}${encode(stored_key)}:{encode(server_key)}"


def ensure_database(
    run: Runner,
    *,
    container: str,
    admin_user: str,
    password: str,
    installation_id: str,
    checkpoint: Callable[[str], None],
    admin_password: str | None = None,
) -> dict[str, Any]:
    """幂等准备本次新库；checkpoint 失败即停止，不自动回退或删除库。"""
    if not isinstance(password, str) or not re.fullmatch(r"[a-f0-9]{64}", password):
        raise DatabaseInstallError("数据库密码必须使用安装器生成的 32 字节十六进制值。")
    if not isinstance(installation_id, str) or not re.fullmatch(r"[a-f0-9]{32}", installation_id):
        raise DatabaseInstallError("安装标识格式无效。")
    marker = "autojobs-install:" + installation_id
    inventory = inspect_database(run, container, admin_user, admin_password)
    _check_ownership(inventory, marker)
    if inventory["role"] is None:
        # 同一事务写角色和标记；断开时全有或全无，不留下可误认领的半角色。
        verifier = _scram_verifier(password)
        _sql(
            run,
            container,
            admin_user,
            (
                "BEGIN;\nCREATE ROLE autojobs LOGIN NOINHERIT NOSUPERUSER NOCREATEDB "
                "NOCREATEROLE NOREPLICATION NOBYPASSRLS PASSWORD '" + verifier + "';\n"
                "COMMENT ON ROLE autojobs IS '" + marker + "';\nCOMMIT;\n"
            ),
            admin_password,
        )
    checkpoint("role_ready")
    if inventory["database"] is None:
        # PostgreSQL 不允许 CREATE DATABASE 放进事务。两步间中断时保留库，重跑拒绝认领。
        _sql(
            run, container, admin_user, "CREATE DATABASE autojobs OWNER autojobs;\n", admin_password
        )
        _sql(
            run,
            container,
            admin_user,
            "COMMENT ON DATABASE autojobs IS '" + marker + "';\n",
            admin_password,
        )
    checkpoint("database_ready")
    current = inspect_database(run, container, admin_user, admin_password)
    _check_ownership(current, marker)
    if current["role"] is None or current["database"] is None:
        raise DatabaseInstallError("新库或角色未按预期创建；请保留现场检查。")
    if current["database"]["public_access"]:
        _sql(
            run,
            container,
            admin_user,
            "REVOKE ALL ON DATABASE autojobs FROM PUBLIC;\n",
            admin_password,
        )
    final = inspect_database(run, container, admin_user, admin_password)
    _check_ownership(final, marker)
    if final["database"] is None or final["database"]["public_access"]:
        raise DatabaseInstallError("独立数据库的 PUBLIC 权限未收紧；未继续启动应用。")
    checkpoint("database_secured")
    return final
