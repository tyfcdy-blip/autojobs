"""隔离验证共享Docker网络、PG17.11、Nginx1.31.1和/autojobs；不接管本机服务。"""

from __future__ import annotations

import argparse
import base64
import json
import os
import re
import secrets
import ssl
import subprocess
import sys
import tempfile
import time
import uuid
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parents[2]


def command(arguments: list[str], *, stdin: str | None = None, timeout: int = 180) -> str:
    try:
        completed = subprocess.run(
            arguments,
            cwd=ROOT,
            input=stdin,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise RuntimeError(f"{arguments[0]} 验证步骤不可用或超时") from error
    if completed.returncode:
        # 环境和临时凭据只在内存/私有临时文件中传递，错误不回显完整子进程响应。
        raise RuntimeError(f"{arguments[0]} 验证步骤失败，退出码 {completed.returncode}")
    return completed.stdout.strip()


def wait_status(client: httpx.Client, path: str, status: int) -> None:
    for _ in range(120):
        try:
            if client.get(path).status_code == status:
                return
        except httpx.TransportError:
            pass
        time.sleep(0.25)
    raise RuntimeError(f"验证接口未就绪：{path}")


def validate_stack(
    frontend: Path, evidence: Path, image: str, agent_python: Path
) -> dict[str, object]:
    marker = uuid.uuid4().hex[:12]
    project = f"autojobs-shared-check-{marker}"
    proxy_network, database_network = project + "-proxy", project + "-database"
    containers: list[str] = []
    networks: list[str] = []
    compose: list[str] = []
    report: dict[str, object] = {"project": project, "passed": False, "cleanup": False}
    database_password = secrets.token_urlsafe(24)
    admin_password = secrets.token_urlsafe(24)
    application_password = secrets.token_urlsafe(24)
    with tempfile.TemporaryDirectory(prefix="shared-stack-", dir=ROOT / "data/tmp") as temporary:
        folder = Path(temporary)
        try:
            for network, internal in ((proxy_network, False), (database_network, True)):
                networks.append(
                    command(
                        [
                            "docker",
                            "network",
                            "create",
                            "--label",
                            f"autojobs.validation={marker}",
                            *(["--internal"] if internal else []),
                            network,
                        ]
                    )
                )
            postgres_env = folder / "postgres.env"
            postgres_env.write_text(
                f"POSTGRES_USER=validation_admin\nPOSTGRES_PASSWORD={database_password}\n"
                "POSTGRES_DB=unrelated_fixture\n",
                encoding="utf-8",
            )
            postgres = command(
                [
                    "docker",
                    "run",
                    "--detach",
                    "--name",
                    project + "-postgres",
                    "--label",
                    f"autojobs.validation={marker}",
                    "--network",
                    database_network,
                    "--network-alias",
                    "existing-postgres",
                    "--env-file",
                    str(postgres_env),
                    "postgres:17.11-bookworm",
                ]
            )
            containers.append(postgres)
            for _ in range(100):
                try:
                    command(
                        [
                            "docker",
                            "exec",
                            postgres,
                            "pg_isready",
                            "-U",
                            "validation_admin",
                            "-d",
                            "unrelated_fixture",
                        ],
                        timeout=10,
                    )
                    break
                except RuntimeError:
                    time.sleep(0.25)
            else:
                raise RuntimeError("独立测试数据库未就绪")
            sql = (
                "CREATE TABLE deployment_sentinel (marker text NOT NULL);\n"
                f"INSERT INTO deployment_sentinel VALUES ('{marker}');\n"
                "CREATE ROLE validation_app LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE "
                f"PASSWORD '{application_password}';\n"
                "CREATE DATABASE autojobs_validation OWNER validation_app;\n"
                "REVOKE ALL ON DATABASE autojobs_validation FROM PUBLIC;\n"
            )
            command(
                [
                    "docker",
                    "exec",
                    "-i",
                    postgres,
                    "psql",
                    "-X",
                    "-v",
                    "ON_ERROR_STOP=1",
                    "-U",
                    "validation_admin",
                    "-d",
                    "unrelated_fixture",
                ],
                stdin=sql,
            )
            report["postgres"] = command(["docker", "exec", postgres, "postgres", "--version"])

            certs = json.loads(
                command(
                    [
                        sys.executable,
                        str(ROOT / "apps/agent/tests/create_tls_certificates.py"),
                    ]
                )
            )
            cert_folder = folder / "certs"
            cert_folder.mkdir()
            for key in ("ca", "leaf", "key"):
                (cert_folder / f"{key}.pem").write_text(certs[key], encoding="ascii")
            configuration = folder / "nginx"
            configuration.mkdir()
            template = (ROOT / "config/deploy/nginx.shared.conf.template").read_text(
                encoding="utf-8"
            )
            rendered = template.replace("__AUTOJOBS_HTML_ROOT__", "/static")
            assert "__AUTOJOBS_" not in rendered
            (configuration / "autojobs.inc").write_text(rendered, encoding="utf-8")
            (configuration / "default.conf").write_text(
                "server { listen 443 ssl; server_name 127.0.0.1;\n"
                "ssl_certificate /certs/leaf.pem; ssl_certificate_key /certs/key.pem;\n"
                'location = /existing/ { return 200 "existing-site"; }\n'
                'location = /api/original { return 200 "existing-api"; }\n'
                'location / { return 404 "existing-site-not-found"; }\n'
                "include /etc/nginx/conf.d/autojobs.inc;\n}\n",
                encoding="utf-8",
            )
            nginx = command(
                [
                    "docker",
                    "run",
                    "--detach",
                    "--name",
                    project + "-nginx",
                    "--label",
                    f"autojobs.validation={marker}",
                    "--network",
                    proxy_network,
                    "--publish",
                    "127.0.0.1::443",
                    "--volume",
                    f"{configuration}:/etc/nginx/conf.d:ro",
                    "--volume",
                    f"{cert_folder}:/certs:ro",
                    "--volume",
                    f"{frontend}:/static:ro",
                    "nginx:1.31.1",
                ]
            )
            containers.append(nginx)
            command(["docker", "exec", nginx, "nginx", "-t"])
            report["nginx"] = command(["docker", "exec", nginx, "sh", "-c", "nginx -v 2>&1"])
            report["compose"] = command(["docker", "compose", "version", "--short"])
            port = json.loads(
                command(
                    [
                        "docker",
                        "inspect",
                        "--format",
                        '{{json (index .NetworkSettings.Ports "443/tcp")}}',
                        nginx,
                    ]
                )
            )[0]["HostPort"]
            origin = f"https://127.0.0.1:{port}"
            environment = folder / ".env.shared"
            environment.write_text(
                f"AUTOJOBS_SERVER_IMAGE={image}\nAUTOJOBS_PROXY_NETWORK={proxy_network}\n"
                f"AUTOJOBS_DATABASE_NETWORK={database_network}\n"
                "AUTOJOBS_DATABASE_URL=postgresql+psycopg://validation_app:"
                f"{application_password}@existing-postgres:5432/autojobs_validation\n"
                f"AUTOJOBS_ALLOWED_ORIGINS=['{origin}']\n".replace("['", '["').replace("']", '"]')
                + "AUTOJOBS_NOTIFICATION_KEY="
                + base64.urlsafe_b64encode(os.urandom(32)).decode()
                + "\n",
                encoding="utf-8",
            )
            compose = [
                "docker",
                "compose",
                "--project-name",
                project,
                "--env-file",
                str(environment),
                "-f",
                str(ROOT / "config/deploy/compose.shared.yml"),
            ]
            parsed = json.loads(
                command([*compose, "--profile", "tools", "config", "--format", "json"])
            )
            assert set(parsed["services"]) == {
                "autojobs-api",
                "autojobs-control",
                "migrate",
            }
            assert all(not value.get("ports") for value in parsed["services"].values())
            assert parsed["networks"]["proxy"]["external"]
            assert parsed["networks"]["database"]["external"]
            assert "notification_egress" in parsed["services"]["autojobs-control"]["networks"]
            command([*compose, "run", "--rm", "migrate"])
            command([*compose, "up", "-d", "autojobs-api", "autojobs-control"])
            create_admin = (
                "import json,sys; from datetime import UTC,datetime; "
                "from autojobs.settings import Settings; from autojobs.persistence.database import Database; "
                "from autojobs.services.auth import create_admin; account=json.load(sys.stdin); "
                "database=Database(Settings()); session=database.sessions(); "
                "create_admin(session,account['username'],account['password'],datetime.now(UTC)); "
                "session.close(); database.close()"
            )
            account = {"username": "shared_validation", "password": admin_password}
            command(
                [*compose, "exec", "-T", "autojobs-api", "python", "-c", create_admin],
                stdin=json.dumps(account),
            )
            context = ssl.create_default_context(cadata=certs["ca"])
            with httpx.Client(
                base_url=origin,
                verify=context,
                trust_env=False,
                timeout=5,
                headers={"Origin": origin},
            ) as client:
                wait_status(client, "/autojobs/api/auth/session", 401)
                assert client.get("/existing/").text == "existing-site"
                assert client.get("/api/original").text == "existing-api"
                assert client.get("/autojobs").status_code == 308
                page = client.get("/autojobs/")
                page.raise_for_status()
                assets = re.findall(r'(?:src|href)="(/autojobs/assets/[^\"]+)"', page.text)
                assert len(assets) >= 2
                for asset in assets:
                    client.get(asset).raise_for_status()
                assert '<div id="app">' in client.get("/autojobs/route-check").text
                login = client.post("/autojobs/api/auth/login", json=account)
                login.raise_for_status()
                assert "Path=/autojobs/" in login.headers["set-cookie"]
                assert "Secure" in login.headers["set-cookie"]
                client.headers["X-CSRF-Token"] = login.json()["csrf_token"]
                for endpoint in (
                    "task-overview",
                    "tasks",
                    "runs",
                    "notifications",
                    "devices",
                ):
                    client.get(f"/autojobs/api/{endpoint}").raise_for_status()
                pairing = client.post(
                    "/autojobs/api/devices/pairing-codes", json={"name": "隔离前缀验证"}
                )
                pairing.raise_for_status()
                probe = command(
                    [
                        str(agent_python),
                        str(ROOT / "tests/integration/shared_agent_probe.py"),
                    ],
                    stdin=json.dumps(
                        {
                            "url": origin + "/autojobs",
                            "ca": certs["ca"],
                            "code": pairing.json()["code"],
                        }
                    ),
                )
                report["agent"] = json.loads(probe)
                task = client.post(
                    "/autojobs/api/tasks",
                    json={
                        "name": "前缀上传验证",
                        "device_id": report["agent"]["device_id"],
                        "python": "C:\\Python312\\python.exe",
                        "queue_timeout_seconds": 60,
                    },
                )
                task.raise_for_status()
                upload = client.post(
                    f"/autojobs/api/tasks/{task.json()['id']}/versions?filename=probe.py",
                    content=b"#" + b"x" * 70000 + b"\n",
                    headers={"Content-Type": "application/octet-stream"},
                )
                upload.raise_for_status()
                assert client.get("/autojobs/api/tasks?page=1&page_size=1").json()["page_size"] == 1
                logout = client.post("/autojobs/api/auth/logout", json={})
                logout.raise_for_status()
                assert "Path=/autojobs/" in logout.headers["set-cookie"]
                assert client.get("/autojobs/api/auth/session").status_code == 401
                report["https_proxy"] = {
                    "tls_verified": True,
                    "cookie_path": "/autojobs/",
                    "large_upload": True,
                    "query_string": True,
                    "original_routes_unchanged": True,
                }

                api_id = command([*compose, "ps", "-q", "autojobs-api"])
                old_ip = command(
                    [
                        "docker",
                        "inspect",
                        "--format",
                        '{{with index .NetworkSettings.Networks "'
                        + proxy_network
                        + '"}}{{.IPAddress}}{{end}}',
                        api_id,
                    ]
                )
                command([*compose, "rm", "--stop", "--force", "autojobs-api"])
                blocker = command(
                    [
                        "docker",
                        "run",
                        "--detach",
                        "--name",
                        project + "-ip-holder",
                        "--label",
                        f"autojobs.validation={marker}",
                        "--network",
                        proxy_network,
                        "--ip",
                        old_ip,
                        "--entrypoint",
                        "python",
                        image,
                        "-c",
                        "import time; time.sleep(120)",
                    ]
                )
                containers.append(blocker)
                command([*compose, "up", "-d", "autojobs-api"])
                new_id = command([*compose, "ps", "-q", "autojobs-api"])
                new_ip = command(
                    [
                        "docker",
                        "inspect",
                        "--format",
                        '{{with index .NetworkSettings.Networks "'
                        + proxy_network
                        + '"}}{{.IPAddress}}{{end}}',
                        new_id,
                    ]
                )
                assert old_ip != new_ip
                wait_status(client, "/autojobs/api/auth/session", 401)
                assert client.get("/existing/").text == "existing-site"
                report["api_recreated_with_new_ip"] = True

            route_check = "from pathlib import Path; assert any(line.split()[1]=='00000000' for line in Path('/proc/net/route').read_text().splitlines()[1:])"
            command(
                [
                    *compose,
                    "exec",
                    "-T",
                    "autojobs-control",
                    "python",
                    "-c",
                    route_check,
                ]
            )
            report["notification_default_route_with_internal_database"] = True
            browser = command(
                ["node", str(ROOT / "tests/integration/shared_browser_probe.mjs")],
                stdin=json.dumps(
                    {
                        "origin": origin,
                        **account,
                        "screenshot": str(evidence / "console-prefix.png"),
                    }
                ),
                timeout=90,
            )
            report["browser"] = json.loads(browser)
            sentinel = command(
                [
                    "docker",
                    "exec",
                    postgres,
                    "psql",
                    "-X",
                    "-At",
                    "-U",
                    "validation_admin",
                    "-d",
                    "unrelated_fixture",
                    "-c",
                    "SELECT marker FROM deployment_sentinel",
                ]
            )
            assert sentinel == marker
            report["unrelated_database_unchanged"] = True
            report["passed"] = True
        finally:
            failures: list[str] = []
            if compose:
                try:
                    command([*compose, "down", "--remove-orphans"])
                except RuntimeError:
                    failures.append("application_cleanup")
            for container in reversed(containers):
                try:
                    owner = command(
                        [
                            "docker",
                            "inspect",
                            "--format",
                            '{{index .Config.Labels "autojobs.validation"}}',
                            container,
                        ]
                    )
                    assert owner == marker
                    command(["docker", "rm", "--force", "--volumes", container])
                except (RuntimeError, AssertionError):
                    failures.append("container_cleanup")
            for network in reversed(networks):
                try:
                    command(["docker", "network", "rm", network])
                except RuntimeError:
                    failures.append("network_cleanup")
            report["cleanup"] = not failures
            report["cleanup_failures"] = failures
            (evidence / "results.json").write_text(
                json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            if failures:
                raise RuntimeError("隔离验证资源清理失败，请检查证据")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--frontend-dir", type=Path, required=True)
    parser.add_argument("--evidence-dir", type=Path, required=True)
    parser.add_argument("--image", default="autojobs-server:local")
    parser.add_argument("--agent-python", type=Path, required=True)
    args = parser.parse_args()
    evidence = args.evidence_dir.resolve()
    evidence.mkdir(parents=True, exist_ok=False)
    report = validate_stack(
        args.frontend_dir.resolve(strict=True),
        evidence,
        args.image,
        args.agent_python.resolve(strict=True),
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
