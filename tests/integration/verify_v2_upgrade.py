"""独占 Docker 中真实初装→1.1 r5 complete→2.0 的连续升级验收。

V2UP-04：旧密码、会话、设备令牌、全部任务内容、通知密文/密钥、ACL及其他项目保留。
V2UP-05：迁移后命令故障必须冻结；resume前滚；真实备份恢复到独立数据库对照。
通过已有安装夹具创建/核验/清理资源；不连接本地试用库，不调用真实机器人。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import ssl
import subprocess
import sys
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx
from verify_server_installer import command, verify
from verify_server_upgrade import SERVICES, UpgradeFixture


class V2UpgradeFixture(UpgradeFixture):
    def __init__(
        self,
        context: dict[str, Any],
        v11: Path,
        candidate: Path,
        *,
        migration_failure: bool,
        migration_target_change: bool = False,
    ) -> None:
        super().__init__(context, v11, normal_upgrade=True)
        self.v11 = v11
        self.v2 = candidate
        self.migration_failure = migration_failure
        self.migration_target_change = migration_target_change
        self.base_compose = list(self.compose)

    def evidence_record(self, filename: str, payload: Any) -> None:
        (self.evidence / filename).write_text(
            json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8"
        )

    def record(self, result: subprocess.CompletedProcess, action: str) -> bool:
        super().record(result, action)
        # 只记录固定命令及公共路径；stdin中的夹具密码和令牌不进入证据。
        self.evidence_record(
            f"upgrade-{self.number:02d}-{action}-command.json",
            {"arguments": result.args, "exit_code": result.returncode},
        )
        return True

    def journal(self) -> dict[str, Any]:
        return json.loads(
            self.python(
                "from pathlib import Path\n"
                f"print(Path({self.old + '/.autojobs-upgrade/current.json'!r}).read_text())\n"
            )
        )

    def select_bundle(self, bundle: Path, name: str) -> None:
        self.candidate = bundle
        self.new = self.mount + "/" + name
        command(["docker", "cp", str(bundle), self.runner + ":" + self.new])

    def select_running_compose(self, record: dict[str, Any]) -> None:
        self.compose = [*self.base_compose, "-f", record["candidate_override"]]

    def historical_files(self) -> dict[str, str]:
        return json.loads(
            self.python(
                "import hashlib,json\nfrom pathlib import Path\n"
                f"root=Path({self.old + '/.autojobs-upgrade'!r})\n"
                "print(json.dumps({str(p):hashlib.sha256(p.read_bytes()).hexdigest() "
                "for p in root.rglob('*') if p.is_file() and p.name not in ('current.json','upgrade.lock')}))\n"
            )
        )

    def shared_services(self) -> dict[str, dict[str, str]]:
        records = {}
        for service in ("postgres", "nginx"):
            state = json.loads(command(["docker", "inspect", self.context[service]]))[0]
            records[service] = {
                "id": state["Id"],
                "started_at": state["State"]["StartedAt"],
            }
        return records

    def await_initial_api(self, client: httpx.Client) -> None:
        self.host(
            [
                *self.compose,
                "exec",
                "-T",
                "autojobs-api",
                "python",
                "-c",
                (
                    "import urllib.request,urllib.error,time\n"
                    "for i in range(30):\n"
                    " try: urllib.request.urlopen('http://127.0.0.1:8000/api/auth/session',timeout=2)\n"
                    " except urllib.error.HTTPError as e:\n"
                    "  if e.code==401: break\n"
                    " except OSError: time.sleep(1)\n"
                    "else: raise SystemExit(1)"
                ),
            ]
        )
        command(["docker", "exec", self.context["nginx"], "nginx", "-s", "reload"])
        self.wait_http(client, 401)

    def application_compatibility(
        self, client: httpx.Client, seeded: dict[str, Any]
    ) -> None:
        session = client.get("/autojobs/api/auth/session")
        assert session.status_code == 200, "原会话失效"
        assert session.json()["user"]["role"] == "admin"
        for task in seeded["tasks"]:
            response = client.get(f"/autojobs/api/tasks/{task['id']}")
            assert response.status_code == 200
            current = response.json()
            assert all(current[key] == value for key, value in task.items()), (
                "旧任务字段改变"
            )
        assert client.get("/autojobs/api/notifications/channels").json()["items"] == [
            seeded["channel"]
        ]
        credentials = {"Authorization": "Bearer " + seeded["device"]["device_token"]}
        identity = client.get("/autojobs/api/agent/self", headers=credentials)
        assert identity.status_code == 200
        assert identity.json()["device_id"] == seeded["device"]["device_id"]
        heartbeat = client.post(
            "/autojobs/api/agent/heartbeat",
            headers=credentials,
            json={
                "protocol_version": "0.1",
                "sequence": identity.json()["last_sequence"] + 1,
                "worker_online": True,
                "active_run": None,
                "machine": seeded["machine"],
            },
        )
        assert heartbeat.status_code == 200
        assert heartbeat.json()["heartbeat_interval_seconds"] == 17
        for username in ("admin_one", "admin_two"):
            login = client.post(
                "/autojobs/api/auth/login",
                json={
                    "username": username,
                    "password": self.context["password"],
                },
            )
            assert login.status_code == 200, "原账号密码失效"
            assert login.json()["user"]["role"] == "admin"
            client.headers["X-CSRF-Token"] = login.json()["csrf_token"]
        self.report["old_passwords_session_device_token_and_task_fields_preserved"] = (
            True
        )

    def verify_mcp(self, client: httpx.Client) -> None:
        created = client.post(
            "/autojobs/api/mcp-tokens",
            json={
                "name": "isolated-upgrade-" + self.context["marker"],
                "profile": "readonly",
            },
        )
        assert created.status_code == 201, "合成MCP令牌创建失败"
        token = created.json()["token"]
        request = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}
        headers = {
            "Accept": "application/json, text/event-stream",
            "MCP-Protocol-Version": "2025-06-18",
        }
        anonymous = client.post("/autojobs/api/mcp/", headers=headers, json=request)
        assert anonymous.status_code == 401, "MCP缺少令牌时未拒绝"
        response = client.post(
            "/autojobs/api/mcp/",
            headers={
                **headers,
                "Authorization": "Bearer " + token,
            },
            json=request,
        )
        assert response.status_code == 200, "Nginx HTTPS MCP认证请求失败"
        names = [tool["name"] for tool in response.json()["result"]["tools"]]
        assert "autojobs_list_tasks" in names
        listed = client.post(
            "/autojobs/api/mcp/",
            headers={
                **headers,
                "Authorization": "Bearer " + token,
            },
            json={
                "jsonrpc": "2.0",
                "id": 2,
                "method": "tools/call",
                "params": {
                    "name": "autojobs_list_tasks",
                    "arguments": {},
                },
            },
        )
        assert listed.status_code == 200
        assert listed.json()["result"].get("isError") is False
        self.evidence_record(
            "mcp-https.json",
            {
                "tls_verified": True,
                "anonymous_status": anonymous.status_code,
                "authenticated_status": response.status_code,
                "tool_count": len(names),
                "list_tasks_status": listed.status_code,
                "tool_is_error": False,
            },
        )
        self.report["nginx_https_mcp_authentication_and_tool_call"] = True

    def verify_migration_freeze(self) -> None:
        self.install_fault_shim()
        self.python(
            "from pathlib import Path\n"
            f"Path({self.mount + '/upgrade-fault-once'!r}).touch()\n"
        )
        self.invoke("apply", expected_success=False)
        blocked = self.journal()
        assert blocked["phase"] == "migration_blocked"
        assert blocked["migration_started"] is True
        assert all(not self.container(service) for service in SERVICES), (
            "迁移失败后应用未冻结"
        )
        consumed = self.python(
            "from pathlib import Path\n"
            f"print(not Path({self.mount + '/upgrade-fault-once'!r}).exists())\n"
        )
        assert consumed == "True", "未命中迁移后故障点"
        revision = command(
            [*self.context["sql"][:-1], "autojobs"],
            stdin="SELECT version_num FROM alembic_version;",
        )
        assert revision == "0004_account_ownership", "故障未发生在实际迁移之后"
        self.invoke("recover", expected_success=False)
        assert self.journal()["phase"] == "migration_blocked"
        assert all(not self.container(service) for service in SERVICES)
        self.invoke("resume", expected_success=True)
        completed = self.journal()
        assert completed["operation_id"] == blocked["operation_id"]
        assert completed["frozen"] == blocked["frozen"], "resume覆盖了原备份基准"
        self.evidence_record(
            "migration-failure-resume.json",
            {
                "failed_phase": blocked["phase"],
                "revision_before_resume": revision,
                "services_stopped": True,
                "fault_consumed": True,
                "recover_kept_frozen": True,
                "original_backup_retained": True,
                "resumed_phase": completed["phase"],
            },
        )
        self.report["post_migration_failure_freezes_and_resume_keeps_backup"] = True

    def verify_changed_migration_target(self) -> None:
        """在真实迁移子进程启动边界改变连接，目标库必须保持无业务表。"""
        wrong_database = "autojobs_wrong_" + self.context["marker"]
        command(
            self.context["sql"],
            stdin=f'CREATE DATABASE "{wrong_database}" OWNER autojobs;',
        )
        before_files = self.original_hashes()
        source = (
            "#!/usr/local/bin/python3\nimport json,os,subprocess,sys\nfrom pathlib import Path\n"
            f"receipt=Path({self.mount + '/migration-target-fault.json'!r})\n"
            "args=sys.argv[1:]\n"
            "if '--name' in args and args[args.index('--name')+1].startswith('autojobs-migration-') and not receipt.exists():\n"
            f" path=Path({self.old + '/.env.shared'!r})\n original=path.read_bytes()\n"
            " lines=original.decode().splitlines(True)\n"
            " matches=[i for i,line in enumerate(lines) if line.startswith('AUTOJOBS_DATABASE_URL=')]\n"
            " assert len(matches)==1\n position=matches[0]\n"
            " assert lines[position].rstrip().endswith('/autojobs')\n"
            f" lines[position]=lines[position].rstrip()[:-len('autojobs')]+{wrong_database!r}+'\\n'\n"
            " try:\n"
            "  path.write_bytes(''.join(lines).encode())\n"
            "  result=subprocess.run(['/usr/local/bin/docker-upgrade-real']+args,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=150)\n"
            " finally: path.write_bytes(original)\n"
            " receipt.write_text(json.dumps({'exit_code':result.returncode,'injected':True,'environment_restored':path.read_bytes()==original,"
            "'context_guard_refused':b'MIGRATION_SETTINGS_CHANGED' in result.stdout}))\n"
            " sys.stdout.buffer.write(result.stdout)\n sys.stderr.buffer.write(result.stderr)\n sys.exit(result.returncode)\n"
            "os.execv('/usr/local/bin/docker-upgrade-real',['docker']+args)\n"
        )
        self.host(
            [
                "python",
                "-c",
                (
                    "import sys;from pathlib import Path;p=Path('/usr/local/bin/docker');"
                    "p.rename('/usr/local/bin/docker-upgrade-real');"
                    "p.write_text(sys.stdin.read().replace('\\r\\n','\\n'));p.chmod(0o755)"
                ),
            ],
            stdin=source,
        )
        self.host(["docker", "--version"])
        self.install_failure_diagnostics()
        self.invoke("apply", expected_success=False)
        blocked = self.journal()
        assert blocked["phase"] == "migration_blocked"
        assert all(not self.container(service) for service in SERVICES)
        receipt = json.loads(
            self.python(
                "from pathlib import Path\n"
                f"print(Path({self.mount + '/migration-target-fault.json'!r}).read_text())\n"
            )
        )
        assert (
            receipt["injected"]
            and receipt["environment_restored"]
            and receipt["exit_code"] != 0
            and receipt["context_guard_refused"]
        )
        assert self.original_hashes() == before_files
        revision = command(
            [*self.context["sql"][:-1], "autojobs"],
            stdin="SELECT version_num FROM alembic_version;",
        )
        assert revision == "0002_platform", "源库在错误连接场景意外迁移"
        target_count = command(
            [*self.context["sql"][:-1], wrong_database],
            stdin=(
                "SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace "
                "WHERE n.nspname='public' AND c.relkind IN ('r','p','S');"
            ),
        )
        assert target_count == "0", "错误目标库已被迁移写入"
        self.invoke("resume", expected_success=True)
        completed = self.journal()
        assert completed["operation_id"] == blocked["operation_id"]
        assert completed["frozen"] == blocked["frozen"]
        self.evidence_record(
            "migration-target-change.json",
            {
                **receipt,
                "blocked_phase": blocked["phase"],
                "source_revision": revision,
                "wrong_target_public_tables_and_sequences": int(target_count),
                "services_stopped": True,
                "resumed_phase": completed["phase"],
                "original_backup_retained": True,
            },
        )
        self.report["changed_migration_database_refused_before_writes_and_resumed"] = (
            True
        )

    def run(self) -> dict[str, object]:
        assert self.host(["python3", "--version"]).startswith("Python 3.6.")
        shared = self.shared_services()
        self.customize_compose()
        with httpx.Client(
            base_url=f"https://127.0.0.1:{self.context['port']}",
            verify=ssl.create_default_context(cafile=str(self.context["ca"])),
            trust_env=False,
            headers={
                "Host": "installer-fixture.invalid",
                "Origin": "https://installer-fixture.invalid",
            },
            timeout=30,
        ) as client:
            self.await_initial_api(client)
            seeded = self.application_seed(client)
            self.seed_application_acl()
            acl = self.application_acl()
            self.host([*self.compose, "up", "-d", "--no-deps", "autojobs-control"])
            initial_files, initial_runtime = (
                self.original_hashes(),
                self.inspect_services(),
            )
            self.select_bundle(self.v11, "upgrade-v11")
            self.invoke("check", expected_success=True)
            self.invoke("apply", expected_success=True)
            v11 = self.journal()
            assert v11["phase"] == "complete"
            assert (
                v11["bundle_sha256"]
                == hashlib.sha256((self.v11 / "manifest.json").read_bytes()).hexdigest()
            )
            self.select_running_compose(v11)
            self.wait_http(client, 200)
            history = self.historical_files()
            assert self.original_hashes() == initial_files
            self.report["real_v11_complete_before_v2"] = True

            self.select_bundle(self.v2, "upgrade-v2")
            self.invoke("check", expected_success=True)
            # 真实活动轮次必须阻断；失败不能改写上一轮已完成的journal。
            queued = client.post(
                f"/autojobs/api/tasks/{seeded['tasks'][0]['id']}/runs",
                json={"request_id": str(uuid4())},
            )
            assert queued.status_code == 201
            self.invoke("apply", expected_success=False)
            assert self.journal() == v11
            cancelled = client.post(
                f"/autojobs/api/runs/{queued.json()['id']}/cancel", json={}
            )
            assert (
                cancelled.status_code == 200
                and cancelled.json()["state"] == "cancelled"
            )
            self.report["active_run_blocks_v2_without_overwriting_v11_journal"] = True
            if self.migration_target_change:
                self.verify_changed_migration_target()
            elif self.migration_failure:
                self.verify_migration_freeze()
            else:
                self.invoke("apply", expected_success=True)
                self.report["normal_v2_apply_completes_without_resume"] = True
            completed = self.journal()
            assert completed["phase"] == "complete"
            assert completed["old_override"] == v11["candidate_override"]
            previous = json.loads(
                self.python(
                    "from pathlib import Path\n"
                    f"print(Path({completed['previous_journal']!r}).read_text())\n"
                )
            )
            assert previous == v11, "上一轮完整journal未保留"
            current_history = self.historical_files()
            assert all(
                current_history.get(path) == digest for path, digest in history.items()
            )
            self.report["v11_journal_override_and_historical_backup_preserved"] = True
            self.select_running_compose(completed)
            self.wait_http(client, 200)
            self.verify_restored_backup(completed["frozen"])
            assert self.application_acl() == acl
            current_files = self.original_hashes()
            manifest = json.loads(
                (self.v2 / "manifest.json").read_text(encoding="utf-8")
            )
            for path, digest in initial_files.items():
                # 新版唯一允许改变原配置的是精确补充MCP路由的AutoJobs片段。
                if path != completed["proxy"]["snippet"]:
                    assert current_files[path] == digest, "原安装配置改变"
            for service, current in self.inspect_services().items():
                assert current["image"] == manifest["image"]["id"], "实际运行镜像不符"
                for field in ("environment", "memory", "fixture_label"):
                    assert current[field] == initial_runtime[service][field], field
            assert (
                self.frontend_index_hash()
                == manifest["files"]["frontend/index.html"]["sha256"]
            )
            migrated = completed.get(
                "post_migration", completed.get("resumed_snapshot")
            )
            assert migrated["revision"] == ["0004_account_ownership"]
            assert migrated["migration_initial"] is True
            for key in (
                "identity",
                "revision",
                "tables",
                "sequences",
                "active_runs",
                "settings_sha256",
                "environment_sha256",
            ):
                assert migrated["legacy_snapshot"][key] == completed["frozen"][key], key
            self.evidence_record(
                "migration-preservation.json",
                {
                    "source_revision": completed["frozen"]["revision"],
                    "target_revision": migrated["revision"],
                    "original_tables": len(completed["frozen"]["tables"]),
                    "migration_initial": True,
                    "database_acl_unchanged": True,
                    "notification_ciphertext_key_and_environment_preserved": True,
                    "original_configuration_except_mcp_fragment_preserved": True,
                    "historical_files_checked": len(history),
                    "record_validation": migrated["validation"],
                },
            )
            self.report["acl_all_original_settings_and_frontend_preserved"] = True
            self.application_compatibility(client, seeded)
            self.verify_mcp(client)
            self.invoke("apply", expected_success=True)
            self.invoke("status", expected_success=True)
            self.report["v2_repeat_apply_after_new_token_write_is_idempotent"] = True
            assert client.get("/existing/").text == "existing-site"
            assert client.get("/api/original").text == "existing-api"
            assert (
                command(self.context["sql"], stdin="SELECT marker FROM sentinel;")
                == self.context["marker"]
            )
            self.report["other_project_routes_and_database_preserved"] = True
            assert self.shared_services() == shared, "共享PostgreSQL或Nginx被重建/重启"
            self.report["shared_postgres_and_nginx_not_restarted"] = True
        return self.report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--old-bundle-dir", required=True, type=Path)
    parser.add_argument("--v11-bundle-dir", required=True, type=Path)
    parser.add_argument("--bundle-dir", required=True, type=Path)
    parser.add_argument("--evidence-dir", required=True, type=Path)
    scenario = parser.add_mutually_exclusive_group()
    scenario.add_argument("--migration-failure", action="store_true")
    scenario.add_argument("--migration-target-change", action="store_true")
    options = parser.parse_args()
    old, v11, candidate = (
        path.resolve(strict=True)
        for path in (options.old_bundle_dir, options.v11_bundle_dir, options.bundle_dir)
    )
    assert (old / "install-container.sh").is_file(), (
        "旧包缺少已验证的Python3.6容器引导入口"
    )
    for path, version in (
        (old, "autojobs-server:20261123-shared"),
        (v11, None),
        (candidate, None),
    ):
        manifest = json.loads((path / "manifest.json").read_text(encoding="utf-8"))
        assert (path / "server-image.tar").is_file(), "候选包尚未完成"
        if version:
            assert manifest["image"]["tag"] == version
    evidence = options.evidence_dir.resolve()
    evidence.mkdir(parents=True, exist_ok=False)
    (evidence / "invocation.json").write_text(
        json.dumps(
            {
                "arguments": [sys.executable, *sys.argv],
                "harness_sha256": hashlib.sha256(
                    Path(__file__).read_bytes()
                ).hexdigest(),
                "scenario": (
                    "migration-target-change"
                    if options.migration_target_change
                    else "migration-failure"
                    if options.migration_failure
                    else "normal"
                ),
                "bundle_manifest_sha256": {
                    name: hashlib.sha256(
                        (path / "manifest.json").read_bytes()
                    ).hexdigest()
                    for name, path in (("old", old), ("v11", v11), ("v2", candidate))
                },
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    report = verify(
        old,
        evidence,
        container_bootstrap=True,
        after_install=lambda context: V2UpgradeFixture(
            context,
            v11,
            candidate,
            migration_failure=options.migration_failure,
            migration_target_change=options.migration_target_change,
        ).run(),
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
