"""在独占本机 PostgreSQL 容器中，用专用普通账号执行现有后端回归。"""

from __future__ import annotations

import argparse
import json
import os
import secrets
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

import psycopg
from psycopg import sql

ROOT = Path(__file__).resolve().parents[2]


def docker(*arguments: str) -> str:
    result = subprocess.run(
        ["docker", *arguments],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=120,
        check=False,
    )
    if result.returncode:
        # 不把可能含环境信息的完整Docker响应写进报告。
        raise RuntimeError(f"Docker {arguments[0]} 失败，退出码 {result.returncode}")
    return result.stdout.strip()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--image", default="postgres:17.11-bookworm")
    parser.add_argument("--evidence-dir", type=Path, required=True)
    args = parser.parse_args()
    evidence = args.evidence_dir.resolve()
    evidence.mkdir(parents=True, exist_ok=False)
    marker = uuid.uuid4().hex
    name = f"autojobs-pg-compat-{marker[:12]}"
    admin_password, application_password = (
        secrets.token_urlsafe(24),
        secrets.token_urlsafe(24),
    )
    container_id: str | None = None
    report: dict[str, object] = {"image": args.image, "passed": False, "cleanup": False}
    try:
        with tempfile.TemporaryDirectory(prefix="pg-compat-", dir=ROOT / "data/tmp") as folder:
            environment_file = Path(folder) / ".env"
            environment_file.write_text(
                f"POSTGRES_USER=validation_admin\nPOSTGRES_PASSWORD={admin_password}\n"
                "POSTGRES_DB=unrelated_fixture\n",
                encoding="utf-8",
            )
            container_id = docker(
                "run",
                "--detach",
                "--name",
                name,
                "--label",
                f"autojobs.validation={marker}",
                "--env-file",
                str(environment_file),
                "--publish",
                "127.0.0.1::5432",
                args.image,
            )
            port = json.loads(
                docker(
                    "inspect",
                    "--format",
                    '{{json (index .NetworkSettings.Ports "5432/tcp")}}',
                    container_id,
                )
            )[0]["HostPort"]
            for _ in range(120):
                try:
                    admin = psycopg.connect(
                        host="127.0.0.1",
                        port=port,
                        user="validation_admin",
                        password=admin_password,
                        dbname="unrelated_fixture",
                        connect_timeout=2,
                        autocommit=True,
                    )
                    break
                except psycopg.OperationalError:
                    time.sleep(0.25)
            else:
                raise RuntimeError("独占PostgreSQL测试容器未就绪")
            with admin:
                report["server_version"] = admin.execute("SHOW server_version").fetchone()[0]
                admin.execute("CREATE TABLE deployment_sentinel (marker text NOT NULL)")
                admin.execute("INSERT INTO deployment_sentinel VALUES (%s)", (marker,))
                admin.execute(
                    sql.SQL(
                        "CREATE ROLE validation_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE "
                        "PASSWORD {}"
                    ).format(sql.Literal(application_password))
                )
                admin.execute("CREATE DATABASE autojobs_validation OWNER validation_app")
                admin.execute("REVOKE ALL ON DATABASE autojobs_validation FROM PUBLIC")
                test_environment = os.environ.copy()
                test_environment["PYTHONUTF8"] = "1"
                test_environment["AUTOJOBS_TEST_DATABASE_URL"] = (
                    f"postgresql+psycopg://validation_app:{application_password}"
                    f"@127.0.0.1:{port}/autojobs_validation"
                )
                command = [sys.executable, "-m", "pytest", "apps/backend/tests", "-q"]
                print(
                    f"隔离数据库版本：{report['server_version']}；开始后端回归。",
                    flush=True,
                )
                result = subprocess.run(
                    command,
                    cwd=ROOT,
                    env=test_environment,
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    timeout=600,
                    check=False,
                )
                output = (
                    (result.stdout + result.stderr)
                    .replace(application_password, "[test-password-redacted]")
                    .replace(admin_password, "[test-password-redacted]")
                )
                (evidence / "backend-tests.log").write_text(output, encoding="utf-8")
                report["command"] = "python -m pytest apps/backend/tests -q"
                report["exit_code"] = result.returncode
                report["unrelated_database_unchanged"] = admin.execute(
                    "SELECT marker FROM deployment_sentinel"
                ).fetchall() == [(marker,)]
                report["ordinary_role"] = admin.execute(
                    "SELECT NOT rolsuper AND NOT rolcreatedb AND NOT rolcreaterole "
                    "FROM pg_roles WHERE rolname = 'validation_app'"
                ).fetchone()[0]
                print(output, end="", flush=True)
                if result.returncode or not report["unrelated_database_unchanged"]:
                    raise RuntimeError("后端回归或独立数据保留检查失败")
                report["passed"] = True
    finally:
        try:
            if container_id:
                owner = docker(
                    "inspect",
                    "--format",
                    '{{index .Config.Labels "autojobs.validation"}}',
                    container_id,
                )
                if owner != marker:
                    raise RuntimeError("测试容器归属不符，拒绝清理")
                docker("rm", "--force", "--volumes", container_id)
                report["cleanup"] = True
        finally:
            (evidence / "results.json").write_text(
                json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )


if __name__ == "__main__":
    main()
