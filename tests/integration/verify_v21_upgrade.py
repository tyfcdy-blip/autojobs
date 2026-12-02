"""独占Linux夹具：真实2.0.1现场增量升级2.1，保留旧身份和配置并验证HTTP API。"""

from __future__ import annotations

import argparse
import hashlib
import json
import ssl
import sys
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx
from verify_server_installer import command, verify
from verify_v201_upgrade import V201UpgradeFixture


class V21UpgradeFixture(V201UpgradeFixture):
    def __init__(
        self,
        context: dict[str, Any],
        v11: Path,
        v2: Path,
        v201: Path,
        candidate: Path,
        *,
        migration_failure: bool,
        target_change: bool = False,
    ) -> None:
        super().__init__(context, v11, v2, v201, failure=False)
        self.v21 = candidate
        self.v21_failure = migration_failure
        self.target_change = target_change

    def changed_target_and_resume(self) -> None:
        """独占空库作为错误目标，真实守护子进程必须在DDL前拒绝。"""
        wrong = "autojobs_wrong_" + self.context["marker"]
        command(self.context["sql"], stdin=f'CREATE DATABASE "{wrong}" OWNER autojobs;')
        before = self.original_hashes()
        receipt_path = self.mount + "/v21-target-change.json"
        source = (
            "#!/usr/local/bin/python3\nimport json,os,subprocess,sys\nfrom pathlib import Path\n"
            f"receipt=Path({receipt_path!r})\nargs=sys.argv[1:]\n"
            "if '--name' in args and args[args.index('--name')+1].startswith('autojobs-migration-') and not receipt.exists():\n"
            f" path=Path({self.old + '/.env.shared'!r})\n original=path.read_bytes()\n"
            " lines=original.decode().splitlines(True)\n"
            " matches=[i for i,line in enumerate(lines) if line.startswith('AUTOJOBS_DATABASE_URL=')]\n"
            " assert len(matches)==1\n position=matches[0]\n"
            " assert lines[position].rstrip().endswith('/autojobs')\n"
            f" lines[position]=lines[position].rstrip()[:-len('autojobs')]+{wrong!r}+'\\n'\n"
            " try:\n"
            "  path.write_bytes(''.join(lines).encode())\n"
            "  result=subprocess.run(['/usr/local/bin/docker-upgrade-real']+args,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=150)\n"
            " finally: path.write_bytes(original)\n"
            " receipt.write_text(json.dumps({'exit_code':result.returncode,'injected':True,"
            "'environment_restored':path.read_bytes()==original,"
            "'settings_guard_refused':b'MIGRATION_SETTINGS_CHANGED' in result.stdout}))\n"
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
        assert all(
            not self.container(service)
            for service in ("autojobs-api", "autojobs-control")
        )
        receipt = json.loads(
            self.python(
                "from pathlib import Path\n"
                + f"print(Path({receipt_path!r}).read_text())\n"
            )
        )
        assert receipt["exit_code"] != 0 and all(
            receipt[key]
            for key in ("injected", "environment_restored", "settings_guard_refused")
        )
        assert self.original_hashes() == before
        revision = command(
            [*self.context["sql"][:-1], "autojobs"],
            stdin="SELECT version_num FROM alembic_version;",
        )
        assert revision == "0004_account_ownership"
        count = command(
            [*self.context["sql"][:-1], wrong],
            stdin="SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace WHERE n.nspname='public' AND c.relkind IN ('r','p','S');",
        )
        assert count == "0"
        self.invoke("resume", expected_success=True)
        assert (
            self.journal()["phase"] == "complete"
            and self.journal()["frozen"] == blocked["frozen"]
        )
        self.evidence_record(
            "v21-target-change.json",
            {
                **receipt,
                "source_revision": revision,
                "wrong_target_tables_and_sequences": 0,
                "services_frozen": True,
                "resumed_phase": "complete",
                "original_backup_retained": True,
            },
        )

    def migration_failure_and_resume(self) -> None:
        self.install_fault_shim()
        self.python(
            f"from pathlib import Path\nPath({self.mount + '/upgrade-fault-once'!r}).touch()\n"
        )
        self.invoke("apply", expected_success=False)
        blocked = self.journal()
        assert blocked["phase"] == "migration_blocked" and blocked["migration_started"]
        assert all(
            not self.container(service)
            for service in ("autojobs-api", "autojobs-control")
        )
        revision = command(
            [*self.context["sql"][:-1], "autojobs"],
            stdin="SELECT version_num FROM alembic_version;",
        )
        assert revision == "0005_external_api"
        consumed = self.python(
            "from pathlib import Path\n"
            + f"print(not Path({self.mount + '/upgrade-fault-once'!r}).exists())\n"
        )
        assert consumed == "True"
        self.invoke("recover", expected_success=False)
        assert self.journal()["phase"] == "migration_blocked"
        self.invoke("resume", expected_success=True)
        resumed = self.journal()
        assert resumed["operation_id"] == blocked["operation_id"]
        assert resumed["frozen"] == blocked["frozen"]
        self.evidence_record(
            "v21-migration-recovery.json",
            {
                "fault_consumed": True,
                "blocked_phase": blocked["phase"],
                "revision_before_resume": revision,
                "services_frozen": True,
                "recover_refused_downgrade": True,
                "resumed_phase": resumed["phase"],
                "original_backup_retained": True,
            },
        )

    def run(self) -> dict[str, object]:
        super().run()
        previous = self.journal()
        shared = self.shared_services()
        history = self.historical_files()
        runtime = self.inspect_services()
        acl = self.application_acl()
        with httpx.Client(
            base_url=f"https://127.0.0.1:{self.context['port']}",
            verify=ssl.create_default_context(cafile=str(self.context["ca"])),
            trust_env=False,
            timeout=30,
            headers={
                "Host": "installer-fixture.invalid",
                "Origin": "https://installer-fixture.invalid",
            },
        ) as client:

            def api(method: str, path: str, **kwargs: Any) -> Any:
                response = client.request(method, "/autojobs/api" + path, **kwargs)
                assert response.is_success, f"夹具API {path} HTTP{response.status_code}"
                return response.json()

            def login(username: str) -> None:
                result = api(
                    "POST",
                    "/auth/login",
                    json={"username": username, "password": self.context["password"]},
                )
                client.headers["X-CSRF-Token"] = result["csrf_token"]

            login("patch_member")
            member_token = api(
                "POST",
                "/mcp-tokens",
                json={"name": "v21-existing-member", "profile": "operator"},
            )["token"]
            personal_task = api("GET", "/tasks")["items"][0]
            login("admin_one")
            platform_token = api(
                "POST",
                "/mcp-tokens",
                json={
                    "name": "v21-existing-platform",
                    "profile": "admin",
                    "data_scope": "platform",
                },
            )["token"]
            channel = api(
                "POST",
                "/notifications/channels",
                json={
                    "name": "v21-signed-disabled",
                    "enabled": False,
                    "offline_delay_seconds": 420,
                    "webhook": "https://oapi.dingtalk.com/robot/send?access_token=synthetic_v21_only_123456789",
                    "secret": "synthetic-v21-signing-key",
                },
            )
            before = {
                "accounts": api("GET", "/accounts"),
                "tasks": api("GET", "/tasks"),
                "channels": api("GET", "/notifications/channels"),
                "mcp_tokens": api("GET", "/mcp-tokens"),
            }
            original_files = self.original_hashes()
            self.select_bundle(self.v21, "upgrade-v21")
            self.invoke("check", expected_success=True)
            if self.target_change:
                self.changed_target_and_resume()
            elif self.v21_failure:
                self.migration_failure_and_resume()
            else:
                self.invoke("apply", expected_success=True)
            completed = self.journal()
            assert completed["phase"] == "complete" and completed["migration_started"]
            assert completed["source_revision"] == "0004_account_ownership"
            assert completed["target_revision"] == "0005_external_api"
            checked = completed.get("post_migration", completed.get("resumed_snapshot"))
            assert (
                checked["revision"] == ["0005_external_api"]
                and checked["migration_initial"]
            )
            for key in (
                "identity",
                "revision",
                "tables",
                "sequences",
                "active_runs",
                "settings_sha256",
                "environment_sha256",
            ):
                assert checked["legacy_snapshot"][key] == completed["frozen"][key], key
            assert completed["old_override"] == previous["candidate_override"]
            archived = json.loads(
                self.python(
                    "from pathlib import Path\n"
                    + f"print(Path({completed['previous_journal']!r}).read_text())\n"
                )
            )
            assert archived == previous
            assert self.original_hashes() == original_files
            assert self.application_acl() == acl and self.shared_services() == shared
            current_history = self.historical_files()
            assert all(
                current_history.get(p) == digest for p, digest in history.items()
            )
            self.select_running_compose(completed)
            self.wait_http(client, 200)
            for path, key in (
                ("/accounts", "accounts"),
                ("/tasks", "tasks"),
                ("/notifications/channels", "channels"),
                ("/mcp-tokens", "mcp_tokens"),
            ):
                assert api("GET", path) == before[key], key
            assert channel["secret_configured"] and not channel["enabled"]
            identity = api(
                "GET",
                "/agent/self",
                headers={
                    "Authorization": "Bearer " + self.seeded["device"]["device_token"]
                },
            )
            assert identity["device_id"] == self.seeded["device"]["device_id"]
            self.rpc(
                client,
                member_token,
                "autojobs_get_task",
                {"task_id": personal_task["id"]},
            )
            mcp_run = self.rpc(
                client,
                platform_token,
                "autojobs_run_task",
                {"task_id": self.seeded["tasks"][0]["id"], "request_id": str(uuid4())},
            )
            assert mcp_run["source"] == "mcp"
            api("POST", f"/runs/{mcp_run['id']}/cancel", json={})
            task_id = self.seeded["tasks"][0]["id"]
            credentials = api(
                "POST",
                "/api-tokens",
                json={
                    "name": "v21-external-system",
                    "allowed_task_ids": [task_id],
                    "scopes": ["runs:read", "runs:execute"],
                    "data_scope": "personal",
                    "expires_in_days": 90,
                },
            )
            headers = {"Authorization": "Bearer " + credentials["token"]}
            body = {"request_id": str(uuid4())}
            submitted = client.post(
                f"/autojobs/api/open/v1/tasks/{task_id}/runs",
                headers=headers,
                json=body,
            )
            assert submitted.status_code == 202
            run = submitted.json()
            repeated = client.post(
                f"/autojobs/api/open/v1/tasks/{task_id}/runs",
                headers=headers,
                json=body,
            )
            assert (
                repeated.status_code == 202
                and repeated.json()["run_id"] == run["run_id"]
            )
            assert run["source"] == "api"
            pending = client.get(
                f"/autojobs/api/open/v1/runs/{run['run_id']}/result", headers=headers
            )
            assert pending.status_code == 202 and pending.json()["result"] is None
            api(
                "PUT",
                "/api-tokens/" + credentials["record"]["id"],
                json={
                    "name": "v21-edited",
                    "allowed_task_ids": [],
                    "scopes": ["runs:read", "runs:execute"],
                    "data_scope": "personal",
                },
            )
            assert (
                client.get(
                    f"/autojobs/api/open/v1/runs/{run['run_id']}/result",
                    headers=headers,
                ).status_code
                == 202
            )
            denied = client.post(
                f"/autojobs/api/open/v1/tasks/{task_id}/runs",
                headers=headers,
                json={"request_id": str(uuid4())},
            )
            assert denied.status_code == 403
            api("POST", f"/runs/{run['run_id']}/cancel", json={})
            terminal = client.get(
                f"/autojobs/api/open/v1/runs/{run['run_id']}/result", headers=headers
            )
            assert (
                terminal.status_code == 200 and terminal.json()["state"] == "cancelled"
            )
            assert "logs" not in terminal.json()
            self.invoke("apply", expected_success=True)
            self.invoke("status", expected_success=True)
            restored = "autojobs_restore_" + self.context["marker"]
            command(self.context["sql"], stdin=f'DROP DATABASE "{restored}";')
            self.verify_restored_backup(completed["frozen"])
            assert client.get("/existing/").text == "existing-site"
            assert client.get("/api/original").text == "existing-api"
            assert self.shared_services() == shared
            manifest = json.loads((self.v21 / "manifest.json").read_text("utf-8"))
            for service, current in self.inspect_services().items():
                assert current["image"] == manifest["image"]["id"]
                for field in ("environment", "memory", "fixture_label"):
                    assert current[field] == runtime[service][field]
            self.report.update(
                v21_legacy_data_projection_unchanged=True,
                v21_old_accounts_tokens_owner_and_signed_channel_preserved=True,
                v21_schema_initial_fields_verified=True,
                v21_api_https_idempotency_edit_and_result=True,
                v21_old_mcp_token_and_new_source_verified=True,
                v21_history_and_backup_preserved=True,
                v21_repeat_after_new_api_data_idempotent=True,
                v21_shared_services_not_restarted=True,
            )
            self.evidence_record("v21-results.json", self.report)
        return self.report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in (
        "old-bundle-dir",
        "v11-bundle-dir",
        "v2-bundle-dir",
        "v201-bundle-dir",
        "bundle-dir",
        "evidence-dir",
    ):
        parser.add_argument("--" + name, required=True, type=Path)
    scenario = parser.add_mutually_exclusive_group()
    scenario.add_argument("--migration-failure", action="store_true")
    scenario.add_argument("--target-change", action="store_true")
    options = parser.parse_args()
    evidence = options.evidence_dir.resolve()
    evidence.mkdir(parents=True, exist_ok=False)
    paths = {
        name: getattr(options, name + "_bundle_dir").resolve()
        for name in ("old", "v11", "v2", "v201")
    }
    paths["candidate"] = options.bundle_dir.resolve()
    (evidence / "invocation.json").write_text(
        json.dumps(
            {
                "arguments": [sys.executable, *sys.argv],
                "harness_sha256": hashlib.sha256(
                    Path(__file__).read_bytes()
                ).hexdigest(),
                "manifest_sha256": {
                    name: hashlib.sha256((p / "manifest.json").read_bytes()).hexdigest()
                    for name, p in paths.items()
                },
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    report = verify(
        paths["old"],
        evidence,
        container_bootstrap=True,
        after_install=lambda context: V21UpgradeFixture(
            context,
            paths["v11"],
            paths["v2"],
            paths["v201"],
            paths["candidate"],
            migration_failure=options.migration_failure,
            target_change=options.target_change,
        ).run(),
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
