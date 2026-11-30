"""在独占 Linux 夹具中实际运行服务器安装脚本，不访问已有项目或生产服务。"""

from __future__ import annotations

import argparse
import json
import secrets
import ssl
import subprocess
import tempfile
import time
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from itertools import chain
from pathlib import Path
from typing import Any

import httpx
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

ROOT = Path(__file__).resolve().parents[2]


def command(
    arguments: list[str], *, stdin: str | None = None, timeout: int = 180
) -> str:
    try:
        completed = subprocess.run(
            arguments,
            cwd=ROOT,
            input=stdin,
            text=True,
            encoding="utf-8",
            capture_output=True,
            check=False,
            timeout=timeout,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError(f"隔离验证命令不可用：{arguments[0]}") from exc
    if completed.returncode:
        raise RuntimeError(
            f"隔离验证命令失败：{arguments[0]}（{completed.returncode}）"
        )
    return completed.stdout.strip()


def certificates() -> dict[str, str]:
    import ipaddress

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = x509.Name(
        [x509.NameAttribute(NameOID.COMMON_NAME, "Installer isolated CA")]
    )
    now = datetime.now(UTC)
    ca = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=1))
        .not_valid_after(now + timedelta(days=1))
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .sign(key, hashes.SHA256())
    )
    leaf_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    leaf = (
        x509.CertificateBuilder()
        .subject_name(
            x509.Name(
                [x509.NameAttribute(NameOID.COMMON_NAME, "installer-fixture.invalid")]
            )
        )
        .issuer_name(subject)
        .public_key(leaf_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=1))
        .not_valid_after(now + timedelta(days=1))
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(
            x509.SubjectAlternativeName(
                [
                    x509.DNSName("installer-fixture.invalid"),
                    x509.IPAddress(ipaddress.ip_address("127.0.0.1")),
                ]
            ),
            critical=False,
        )
        .sign(key, hashes.SHA256())
    )
    return {
        "ca": ca.public_bytes(serialization.Encoding.PEM).decode(),
        "leaf": leaf.public_bytes(serialization.Encoding.PEM).decode(),
        "key": leaf_key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        ).decode(),
    }


def verify(
    bundle: Path,
    evidence: Path,
    *,
    container_bootstrap: bool = False,
    after_install: Callable[[dict[str, Any]], dict[str, object]] | None = None,
) -> dict[str, object]:
    marker = uuid.uuid4().hex[:12]
    project = "autojobs-install-check-" + marker
    label = "autojobs.installer.validation=" + marker
    proxy, database = project + "-proxy", project + "-database"
    volume, runner, postgres, nginx = (
        project + suffix for suffix in ("-files", "-runner", "-postgres", "-nginx")
    )
    image = project + ":runner"
    containers: list[str] = []
    networks: list[str] = []
    volumes: list[str] = []
    report: dict[str, object] = {"project": project, "passed": False, "cleanup": False}
    password = secrets.token_urlsafe(24)
    with tempfile.TemporaryDirectory(
        prefix=project, dir=ROOT / "data/tmp"
    ) as temporary:
        folder = Path(temporary)
        try:
            (folder / "Dockerfile").write_text(
                (
                    "FROM python:3.6.15-slim-buster\n"
                    if container_bootstrap
                    else "FROM python:3.12-slim-bookworm\n"
                )
                + "COPY --from=docker:26-cli /usr/local/bin/docker /usr/local/bin/docker\n"
                "COPY --from=docker:26-cli /usr/local/libexec/docker/cli-plugins/docker-compose "
                "/usr/local/libexec/docker/cli-plugins/docker-compose\n",
                encoding="utf-8",
            )
            command(["docker", "build", "-t", image, str(folder)], timeout=300)
            command(["docker", "volume", "create", "--label", label, volume])
            volumes.append(volume)
            mount = command(
                ["docker", "volume", "inspect", volume, "--format", "{{.Mountpoint}}"]
            )
            for name, internal in ((proxy, False), (database, True)):
                command(
                    [
                        "docker",
                        "network",
                        "create",
                        "--label",
                        label,
                        *(["--internal"] if internal else []),
                        name,
                    ]
                )
                networks.append(name)
            command(
                [
                    "docker",
                    "run",
                    "-d",
                    "--name",
                    runner,
                    "--label",
                    label,
                    "--network",
                    proxy,
                    "--mount",
                    f"type=bind,source={mount},target={mount}",
                    "--mount",
                    "type=bind,source=/var/run/docker.sock,target=/var/run/docker.sock",
                    "-e",
                    f"SSL_CERT_FILE={mount}/cert/ca.pem",
                    image,
                    "sleep",
                    "infinity",
                ]
            )
            containers.append(runner)
            certs = certificates()
            original = (
                "server { listen 443 ssl; server_name installer-fixture.invalid;\n"
                "ssl_certificate /etc/nginx/cert/leaf.pem;\n"
                "ssl_certificate_key /etc/nginx/cert/key.pem;\n"
                'location = /existing/ { return 200 "existing-site"; }\n'
                'location = /api/original { return 200 "existing-api"; }\n'
                'location / { return 404 "existing-site-not-found"; }\n}\n'
            )
            files = {
                "conf/site.conf": original,
                "nginx.conf": "events {}\nhttp { include /etc/nginx/conf.d/*.conf; }\n",
                **{f"cert/{name}.pem": value for name, value in certs.items()},
            }
            command(
                [
                    "docker",
                    "exec",
                    "-i",
                    runner,
                    "python",
                    "-c",
                    (
                        "import json,sys;from pathlib import Path;root=Path(sys.argv[1]);"
                        "[(root/name).parent.mkdir(parents=True,exist_ok=True) or "
                        "(root/name).write_text(value) for name,value in json.load(sys.stdin).items()];"
                        "(root/'html').mkdir()"
                    ),
                    mount,
                ],
                stdin=json.dumps(files),
            )
            command(["docker", "cp", str(bundle), runner + ":" + mount + "/release"])
            if container_bootstrap:
                # 模拟真实Linux宿主文件：子容器bind源必须同时对daemon可见。
                command(
                    [
                        "docker",
                        "exec",
                        runner,
                        "python",
                        "-c",
                        "import shutil,os;from pathlib import Path;r=Path("
                        + repr(mount)
                        + ");"
                        "(r/'tools').mkdir();(r/'docker-config/cli-plugins').mkdir(parents=True);"
                        "shutil.copy2('/usr/local/bin/docker',r/'tools/docker');"
                        "shutil.copy2('/usr/local/libexec/docker/cli-plugins/docker-compose',r/'docker-config/cli-plugins/docker-compose');"
                        "os.chown(str(r/'conf/site.conf'),321,654);os.chmod(str(r/'conf/site.conf'),0o640)",
                    ]
                )
                report["bootstrap_python"] = command(
                    ["docker", "exec", runner, "python3", "--version"]
                )
            command(
                [
                    "docker",
                    "cp",
                    str(ROOT / "tests/integration/installer_pty_probe.py"),
                    runner + ":" + mount + "/pty_probe.py",
                ]
            )
            (folder / "postgres.env").write_text(
                f"POSTGRES_USER=fixture_admin\nPOSTGRES_PASSWORD={password}\n"
                "POSTGRES_DB=unrelated_fixture\n",
                encoding="utf-8",
            )
            command(
                [
                    "docker",
                    "run",
                    "-d",
                    "--name",
                    postgres,
                    "--label",
                    label,
                    "--network",
                    database,
                    "--env-file",
                    str(folder / "postgres.env"),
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
                            "-h",
                            "127.0.0.1",
                            "-U",
                            "fixture_admin",
                            "-d",
                            "unrelated_fixture",
                        ],
                        timeout=5,
                    )
                    break
                except RuntimeError:
                    time.sleep(0.25)
            else:
                raise RuntimeError("隔离数据库未就绪")
            sql = [
                "docker",
                "exec",
                "-i",
                postgres,
                "psql",
                "-X",
                "-At",
                "-v",
                "ON_ERROR_STOP=1",
                "-U",
                "fixture_admin",
                "-d",
                "unrelated_fixture",
            ]
            command(
                sql,
                stdin="CREATE TABLE sentinel(marker text);\n"
                f"INSERT INTO sentinel VALUES ('{marker}');\n",
            )
            command(
                [
                    "docker",
                    "run",
                    "-d",
                    "--name",
                    nginx,
                    "--label",
                    label,
                    "--network",
                    proxy,
                    "--network-alias",
                    "installer-fixture.invalid",
                    "-p",
                    "127.0.0.1::443",
                    *chain.from_iterable(
                        (
                            [
                                "--mount",
                                f"type=bind,source={mount}/{source},target={target}",
                            ]
                            for source, target in (
                                ("conf", "/etc/nginx/conf.d"),
                                ("html", "/etc/nginx/html"),
                                ("cert", "/etc/nginx/cert"),
                                ("nginx.conf", "/etc/nginx/nginx.conf"),
                            )
                        ),
                    ),
                    "nginx:1.31.1",
                ]
            )
            containers.append(nginx)
            port = command(["docker", "port", nginx, "443/tcp"]).split(":")[-1]
            report["compose"] = command(
                ["docker", "exec", runner, "docker", "compose", "version", "--short"]
            )
            report["nginx"] = "1.31.1"
            report["postgres"] = "17.11"
            arguments = [
                "env",
                "DOCKER_CONTEXT=nonexistent-installer-fixture",
                "DOCKER_HOST=tcp://127.0.0.1:9",
                "DOCKER_TLS_VERIFY=1",
                "bash",
                f"{mount}/release/"
                + ("install-container.sh" if container_bootstrap else "install.sh"),
            ]
            if container_bootstrap:
                arguments[1:1] = [
                    "PATH=" + mount + "/tools:/usr/local/bin:/usr/bin:/bin",
                    "DOCKER_CONFIG=" + mount + "/docker-config",
                ]
            options = [
                "--bundle-dir",
                mount + "/release",
                "--nginx-container",
                nginx,
                "--postgres-container",
                postgres,
                "--proxy-network",
                proxy,
                "--database-network",
                database,
                "--project-name",
                project,
                "--public-url",
                "https://installer-fixture.invalid/autojobs/",
            ]
            if container_bootstrap:
                options += ["--nginx-root", mount]
            invocation_counts: dict[str, int] = {}

            def invoke(action: str) -> dict[str, object]:
                probe = subprocess.run(
                    ["docker", "exec", "-i", runner, "python", mount + "/pty_probe.py"],
                    input=json.dumps(
                        {
                            "arguments": [*arguments, action, *options],
                            "password": password,
                        }
                    ),
                    text=True,
                    encoding="utf-8",
                    capture_output=True,
                    timeout=360,
                    check=False,
                )
                if probe.returncode:
                    (evidence / (action + "-probe-error.json")).write_text(
                        json.dumps(
                            {
                                "exit_code": probe.returncode,
                                "stdout": probe.stdout.replace(password, "[redacted]"),
                                "stderr": probe.stderr.replace(password, "[redacted]"),
                            },
                            ensure_ascii=False,
                            indent=2,
                        ),
                        encoding="utf-8",
                    )
                    raise RuntimeError("隔离PTY探针失败，详见已脱敏的probe-error证据")
                response = json.loads(probe.stdout)
                invocation_counts[action] = invocation_counts.get(action, 0) + 1
                (
                    evidence / f"{action}-{invocation_counts[action]:02d}.json"
                ).write_text(
                    json.dumps(response, ensure_ascii=False, indent=2), encoding="utf-8"
                )
                (evidence / (action + "-latest.json")).write_text(
                    json.dumps(response, ensure_ascii=False, indent=2), encoding="utf-8"
                )
                return response

            checked = invoke("check")
            assert checked["exit_code"] == 0, "预检失败"
            report["local_socket_overrides_context_environment"] = True
            command(sql, stdin="CREATE ROLE autojobs NOLOGIN;")
            collision = invoke("check")
            assert collision["exit_code"] != 0, "同名未知角色没有被拒绝"
            command(sql, stdin="DROP ROLE autojobs;")
            report["unknown_role_collision_refused"] = True
            failed = {"prompts": 0}
            if not container_bootstrap:
                # 仅夹具CLI包装器让一次nginx -t读取非法配置；不篡改待恢复文件。
                shim = (
                    "#!/usr/local/bin/python3\nimport os,sys,json\nfrom pathlib import Path\n"
                    f"root=Path({mount!r})\nfragment=root/'conf/autojobs.locations.inc'\n"
                    "with (root/'shim-checks.log').open('a') as stream: stream.write(json.dumps({'command':sys.argv[1:4],'test':'-t' in sys.argv,'fragment':fragment.exists(),'armed':(root/'inject-once').exists()})+'\\n')\n"
                    f"if {nginx!r} in sys.argv and '-t' in sys.argv and fragment.exists() "
                    "and (root/'inject-once').exists():\n"
                    "    (root/'inject-once').unlink()\n"
                    "    sys.argv.extend(['-c','/etc/nginx/conf.d/fixture-invalid.inc'])\n"
                    "os.execv('/usr/local/bin/docker-real',['docker',*sys.argv[1:]])\n"
                )
                command(
                    [
                        "docker",
                        "exec",
                        "-i",
                        runner,
                        "python",
                        "-c",
                        (
                            "import sys,shutil;from pathlib import Path;r=Path(sys.argv[1]);"
                            "(r/'bin').mkdir();p=r/'bin/docker';p.write_text(sys.stdin.read().replace('\\r\\n','\\n'));"
                            "p.chmod(0o755);(r/'inject-once').touch();"
                            "(r/'conf/fixture-invalid.inc').write_text('invalid_fixture_directive;\\n');"
                            "Path('/usr/local/bin/docker').rename('/usr/local/bin/docker-real');"
                            "shutil.copy2(p,'/usr/local/bin/docker')"
                        ),
                        mount,
                    ],
                    stdin=shim,
                )
                original_arguments = arguments[:]
                arguments[:] = [
                    "env",
                    "PATH=" + mount + "/bin:/usr/local/bin:/usr/bin:/bin",
                    *arguments,
                ]
                failed = invoke("install")
                shim_log = command(
                    ["docker", "exec", runner, "cat", mount + "/shim-checks.log"]
                )
                (evidence / "shim-checks.log").write_text(shim_log, encoding="utf-8")
                (evidence / "nginx-failure.json").write_text(
                    json.dumps(failed, ensure_ascii=False, indent=2), encoding="utf-8"
                )
                assert failed["exit_code"] != 0, "注入的真实Nginx配置错误没有导致失败"
                assert (
                    command(
                        ["docker", "exec", runner, "cat", mount + "/conf/site.conf"]
                    )
                    == original.strip()
                )
                command(["docker", "exec", nginx, "nginx", "-t"])
                report["nginx_failure_restores_original"] = True
                arguments[:] = original_arguments
            installed = invoke("install")
            assert installed["exit_code"] == 0, "首次安装失败"
            assert installed["prompts"] + failed["prompts"] == 4, (
                "没有验证两个管理员真实隐藏输入"
            )
            report["admin_hidden_input"] = True
            repeated = invoke("install")
            assert repeated["exit_code"] == 0 and repeated["prompts"] == 0, (
                "重复安装不幂等"
            )
            report["install_repeat"] = True
            if container_bootstrap:
                owner = command(
                    [
                        "docker",
                        "exec",
                        runner,
                        "stat",
                        "-c",
                        "%u:%g:%a",
                        mount + "/conf/site.conf",
                    ]
                )
                assert owner == "321:654:640", "原子写入未保留原站点属主或权限"
                report["nonroot_site_owner_mode_preserved"] = True
            lock_marker = mount + "/lock-ready.pid"
            command(
                [
                    "docker",
                    "exec",
                    "-d",
                    runner,
                    "python",
                    "-c",
                    "import fcntl,os,time;from pathlib import Path;"
                    "stream=Path("
                    + repr(mount + "/release/.autojobs-install/install.lock")
                    + ").open('a');"
                    "fcntl.flock(stream,fcntl.LOCK_EX);"
                    "Path("
                    + repr(lock_marker)
                    + ").write_text(str(os.getpid()));time.sleep(90)",
                ]
            )
            for _ in range(30):
                try:
                    command(["docker", "exec", runner, "test", "-f", lock_marker])
                    break
                except RuntimeError:
                    time.sleep(0.1)
            else:
                raise RuntimeError("夹具安装锁未就绪")
            locked = invoke("install")
            (evidence / "install-lock-refusal.json").write_text(
                json.dumps(locked, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            assert locked["exit_code"] != 0 and "另一个安装操作" in locked["output"], (
                "同目录并发安装未拒绝"
            )
            command(
                [
                    "docker",
                    "exec",
                    runner,
                    "python",
                    "-c",
                    "import os,signal;from pathlib import Path;p=Path("
                    + repr(lock_marker)
                    + ");"
                    "pid=int(p.read_text());command=Path('/proc')/str(pid)/'cmdline';"
                    "assert str(p).encode() in command.read_bytes();os.kill(pid,signal.SIGTERM);p.unlink()",
                ]
            )
            report["concurrent_install_refused"] = True
            ca = folder / "ca.pem"
            ca.write_text(certs["ca"], encoding="ascii")
            with httpx.Client(
                base_url=f"https://127.0.0.1:{port}",
                verify=ssl.create_default_context(cafile=str(ca)),
                timeout=15,
                headers={"Host": "installer-fixture.invalid"},
            ) as client:
                assert client.get("/existing/").text == "existing-site"
                assert client.get("/api/original").text == "existing-api"
                assert client.get("/autojobs/").status_code == 200
                assert client.get("/autojobs/api/auth/session").status_code == 401
                report["https_and_old_routes"] = True
            assert invoke("start")["exit_code"] == 0, "启动control失败"
            assert invoke("status")["exit_code"] == 0, "状态检查失败"
            compose = [
                "docker",
                "compose",
                "--project-name",
                project,
                "--env-file",
                mount + "/release/.env.shared",
                "-f",
                mount + "/release/compose.shared.yml",
            ]
            if after_install is not None:
                # 升级验收复用同一真实旧版安装和有归属校验的清理，不执行卸载式回退。
                report.update(
                    after_install(
                        {
                            "runner": runner,
                            "mount": mount,
                            "project": project,
                            "postgres": postgres,
                            "nginx": nginx,
                            "proxy": proxy,
                            "database_network": database,
                            "password": password,
                            "compose": compose,
                            "sql": sql,
                            "marker": marker,
                            "port": port,
                            "ca": ca,
                            "evidence": evidence,
                        }
                    )
                )
                report["passed"] = True
                return report
            seed = """
from autojobs.settings import Settings
from autojobs.persistence.database import Database
from autojobs.persistence.models import Device
from autojobs.persistence.operations import Task
from autojobs.main import utc_now
import secrets
database=Database(Settings())
try:
    with database.sessions() as session:
        device=Device(name='installer_rollback_guard',token_hash=secrets.token_hex(32),created_at=utc_now(),machine={'hostname':'isolated','os_version':'fixture','python_version':'3.12','agent_version':'0.4.0'},worker_online=False)
        session.add(device)
        session.flush()
        task=Task(name='installer_rollback_guard',device_id=device.id,configuration={'schedule_enabled':True},created_at=utc_now(),updated_at=utc_now())
        session.add(task)
        session.commit()
finally:
    database.close()
"""
            command(
                [
                    "docker",
                    "exec",
                    "-i",
                    runner,
                    *compose,
                    "run",
                    "--rm",
                    "-T",
                    "autojobs-api",
                    "python",
                    "-",
                ],
                stdin=seed,
            )
            refusal = invoke("rollback")
            (evidence / "rollback-refusal.json").write_text(
                json.dumps(refusal, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            assert refusal["exit_code"] != 0, "启用的定时未阻止回退"
            running = command(
                [
                    "docker",
                    "ps",
                    "--filter",
                    "label=com.docker.compose.project=" + project,
                    "--format",
                    '{{.Label "com.docker.compose.service"}}',
                ]
            )
            assert set(running.splitlines()) == {"autojobs-api", "autojobs-control"}, (
                "拒绝回退后未恢复原服务"
            )
            report["rollback_refusal_preserves_running_services"] = True
            command(
                [
                    "docker",
                    "exec",
                    "-i",
                    runner,
                    *compose,
                    "run",
                    "--rm",
                    "-T",
                    "autojobs-api",
                    "python",
                    "-",
                ],
                stdin="""
from sqlalchemy import delete
from autojobs.settings import Settings
from autojobs.persistence.database import Database
from autojobs.persistence.models import Device
from autojobs.persistence.operations import Task
database=Database(Settings())
try:
    with database.sessions() as session:
        session.execute(delete(Task).where(Task.name=='installer_rollback_guard'))
        session.execute(delete(Device).where(Device.name=='installer_rollback_guard'))
        session.commit()
finally:
    database.close()
""",
            )
            assert invoke("rollback")["exit_code"] == 0, "首次回退失败"
            restored = command(
                ["docker", "exec", runner, "cat", mount + "/conf/site.conf"]
            )
            assert restored == original.strip(), "既有配置回退不一致"
            assert command(sql, stdin="SELECT marker FROM sentinel;") == marker
            assert (
                command(
                    sql,
                    stdin="SELECT datname FROM pg_database WHERE datname='autojobs';",
                )
                == "autojobs"
            )
            resumed = invoke("install")
            (evidence / "reinstall-after-rollback.json").write_text(
                json.dumps(resumed, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            assert resumed["exit_code"] == 0 and resumed["prompts"] == 0, (
                "回退后重装失败或重置账号"
            )
            with httpx.Client(
                base_url=f"https://127.0.0.1:{port}",
                verify=ssl.create_default_context(cafile=str(ca)),
                timeout=15,
                headers={"Host": "installer-fixture.invalid"},
            ) as client:
                assert client.get("/autojobs/").status_code == 200
                assert client.get("/autojobs/api/auth/session").status_code == 401
                assert client.get("/existing/").text == "existing-site"
            report["reinstall_after_rollback"] = True
            report.update(
                {
                    "rollback_keeps_new_database": True,
                    "original_configuration_restored": True,
                    "unrelated_database_unchanged": True,
                    "passed": True,
                }
            )
        finally:
            failures = []
            # 先清本夹具专属Compose项目，再删除有所有权标签的基础资源。
            try:
                ids = command(
                    [
                        "docker",
                        "ps",
                        "-aq",
                        "--filter",
                        "label=com.docker.compose.project=" + project,
                    ]
                ).split()
                if ids:
                    command(["docker", "rm", "-fv", *ids])
                owned_networks = command(
                    [
                        "docker",
                        "network",
                        "ls",
                        "-q",
                        "--filter",
                        "label=com.docker.compose.project=" + project,
                    ]
                ).split()
                for network in owned_networks:
                    if network not in networks:
                        command(["docker", "network", "rm", network])
            except RuntimeError:
                failures.append("application_cleanup")
            for resource, category in (
                [(name, "container") for name in reversed(containers)]
                + [(name, "network") for name in reversed(networks)]
                + [(name, "volume") for name in volumes]
            ):
                try:
                    key = "Config.Labels" if category == "container" else "Labels"
                    owner = command(
                        [
                            "docker",
                            category,
                            "inspect",
                            resource,
                            "--format",
                            "{{index ." + key + ' "autojobs.installer.validation"}}',
                        ]
                    )
                    assert owner == marker
                    command(
                        [
                            "docker",
                            category,
                            "rm",
                            *(["-fv"] if category == "container" else []),
                            resource,
                        ]
                    )
                except (RuntimeError, AssertionError):
                    failures.append(category + "_cleanup")
            try:
                command(["docker", "image", "rm", image])
            except RuntimeError:
                failures.append("runner_image_cleanup")
            report["cleanup"] = not failures
            report["cleanup_failures"] = failures
            (evidence / "results.json").write_text(
                json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            if failures:
                raise RuntimeError("隔离夹具资源清理失败，检查results.json")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle-dir", type=Path, required=True)
    parser.add_argument("--evidence-dir", type=Path, required=True)
    parser.add_argument(
        "--container-bootstrap",
        action="store_true",
        help="Python3.6宿主借交付镜像运行安装器",
    )
    options = parser.parse_args()
    evidence = options.evidence_dir.resolve()
    evidence.mkdir(parents=True, exist_ok=False)
    print(
        json.dumps(
            verify(
                options.bundle_dir.resolve(strict=True),
                evidence,
                container_bootstrap=options.container_bootstrap,
            ),
            ensure_ascii=False,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
