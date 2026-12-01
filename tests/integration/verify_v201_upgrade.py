"""独占Linux/Python3.6夹具：真实2.0完成后保留成员、令牌与归属升级2.0.1。"""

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
from verify_v2_upgrade import V2UpgradeFixture


class V201UpgradeFixture(V2UpgradeFixture):
    def __init__(
        self,
        context: dict[str, Any],
        v11: Path,
        v2: Path,
        patch: Path,
        *,
        failure: bool,
    ):
        super().__init__(
            context, v11, v2, migration_failure=False, migration_target_change=False
        )
        self.patch, self.failure = patch, failure
        self.seeded: dict[str, Any] = {}

    def application_compatibility(
        self, client: httpx.Client, seeded: dict[str, Any]
    ) -> None:
        self.seeded = seeded
        super().application_compatibility(client, seeded)

    def rpc(
        self, client: httpx.Client, token: str, name: str, arguments: dict[str, Any]
    ) -> dict[str, Any]:
        response = client.post(
            "/autojobs/api/mcp/",
            headers={
                "Authorization": "Bearer " + token,
                "Accept": "application/json, text/event-stream",
                "MCP-Protocol-Version": "2025-06-18",
            },
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "tools/call",
                "params": {"name": name, "arguments": arguments},
            },
        )
        assert response.status_code == 200
        result = response.json()["result"]
        assert result.get("isError") is False, "MCP操作被拒绝"
        return result["structuredContent"]

    def run(self) -> dict[str, object]:
        super().run()
        prior = self.journal()
        old_hashes, runtime, shared = (
            self.original_hashes(),
            self.inspect_services(),
            self.shared_services(),
        )
        history = self.historical_files()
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
                session = api(
                    "POST",
                    "/auth/login",
                    json={"username": username, "password": self.context["password"]},
                )
                client.headers["X-CSRF-Token"] = session["csrf_token"]

            login("admin_one")
            account = api(
                "POST",
                "/accounts",
                json={
                    "username": "patch_member",
                    "password": self.context["password"],
                    "role": "member",
                },
            )
            platform_token = api(
                "POST",
                "/mcp-tokens",
                json={
                    "name": "patch-platform",
                    "profile": "admin",
                    "data_scope": "platform",
                },
            )["token"]
            login("patch_member")
            personal_token = api(
                "POST",
                "/mcp-tokens",
                json={"name": "patch-personal", "profile": "operator"},
            )["token"]
            personal = api(
                "POST",
                "/tasks",
                json={
                    "name": "patch-personal-task",
                    "device_id": self.seeded["device"]["device_id"],
                    "python": r"C:\Python312\python.exe",
                    "queue_timeout_seconds": 1234,
                },
            )
            assert personal["created_by"] == account["id"]
            login("admin_one")
            accounts_before = api("GET", "/accounts")
            tasks_before = api("GET", "/tasks")
            channels_before = api("GET", "/notifications/channels")
            self.select_bundle(self.patch, "upgrade-v201")
            self.invoke("check", expected_success=True)
            queued = api(
                "POST",
                f"/tasks/{self.seeded['tasks'][0]['id']}/runs",
                json={"request_id": str(uuid4())},
            )
            self.invoke("apply", expected_success=False)
            assert self.journal() == prior
            api("POST", f"/runs/{queued['id']}/cancel", json={})
            if self.failure:
                self.install_fault_shim()
                self.python(
                    f"from pathlib import Path\nPath({self.mount + '/upgrade-fault-once'!r}).touch()\n"
                )
                self.invoke("apply", expected_success=False)
                recovered = self.journal()
                assert recovered["phase"] == "recovered" and not recovered.get(
                    "migration_started"
                )
                self.wait_http(client, 200)
                self.report["patch_preopen_failure_restores_real_v2"] = True
                identity = api(
                    "GET",
                    "/agent/self",
                    headers={
                        "Authorization": "Bearer "
                        + self.seeded["device"]["device_token"]
                    },
                )
                payload = {
                    "token": self.seeded["device"]["device_token"],
                    "body": {
                        "protocol_version": "0.1",
                        "sequence": identity["last_sequence"] + 1,
                        "worker_online": True,
                        "active_run": None,
                        "machine": self.seeded["machine"],
                    },
                }
                self.host(
                    [
                        "python",
                        "-c",
                        (
                            "import os,sys;from pathlib import Path;os.umask(0o077);"
                            f"Path({self.mount + '/upgrade-heartbeat-fault.json'!r}).write_text(sys.stdin.read())"
                        ),
                    ],
                    stdin=json.dumps(payload),
                )
                self.invoke("apply", expected_success=False)
                blocked = self.journal()
                assert blocked["phase"] == "recovery_blocked" and not blocked.get(
                    "migration_started"
                )
                self.invoke("recover", expected_success=False)
                assert self.journal()["phase"] == "recovery_blocked"
                self.invoke("resume", expected_success=True)
                self.report[
                    "patch_postopen_heartbeat_blocks_downgrade_and_resume_preserves_it"
                ] = True
            else:
                self.invoke("apply", expected_success=True)
            completed = self.journal()
            assert completed["phase"] == "complete" and not completed.get(
                "migration_started"
            )
            assert (
                completed["source_revision"]
                == completed["target_revision"]
                == "0004_account_ownership"
            )
            checked = completed.get("post_migration", completed.get("resumed_snapshot"))
            # 无迁移路径不以migration_initial限制真实2.0成员及令牌；原始全库摘要必须一致。
            if not self.failure:
                for key in (
                    "identity",
                    "revision",
                    "tables",
                    "sequences",
                    "active_runs",
                    "settings_sha256",
                    "environment_sha256",
                ):
                    assert completed["frozen"][key] == checked[key], key
                assert checked["migration_initial"] is False
            assert self.original_hashes() == old_hashes
            assert self.application_acl() == acl
            assert self.shared_services() == shared
            current_history = self.historical_files()
            assert all(
                current_history.get(p) == digest for p, digest in history.items()
            )
            previous = json.loads(
                self.python(
                    "from pathlib import Path\n"
                    + f"print(Path({completed['previous_journal']!r}).read_text())\n"
                )
            )
            assert previous["phase"] in ("complete", "recovered")
            self.select_running_compose(completed)
            self.wait_http(client, 200)
            assert api("GET", "/accounts") == accounts_before
            assert api("GET", "/tasks") == tasks_before
            current_channels = api("GET", "/notifications/channels")
            for old, current in zip(
                channels_before["items"], current_channels["items"], strict=True
            ):
                assert all(current[key] == value for key, value in old.items())
                assert current["offline_delay_seconds"] == 300
            self.rpc(
                client, personal_token, "autojobs_get_task", {"task_id": personal["id"]}
            )
            updated = self.rpc(
                client,
                platform_token,
                "autojobs_update_notification_channel",
                {
                    "channel_id": self.seeded["channel"]["id"],
                    "name": self.seeded["channel"]["name"],
                    "enabled": False,
                    "offline_delay_seconds": 420,
                },
            )
            assert updated["offline_delay_seconds"] == 420
            # 删除只操作禁用的合成机器人，不发送外部测试通知。
            deleted = self.rpc(
                client,
                platform_token,
                "autojobs_delete_notification_channel",
                {"channel_id": self.seeded["channel"]["id"]},
            )
            assert deleted["deleted"] is True
            assert api("GET", "/notifications/channels")["items"] == []
            self.invoke("apply", expected_success=True)
            self.invoke("status", expected_success=True)
            manifest = json.loads((self.patch / "manifest.json").read_text("utf-8"))
            for service, current in self.inspect_services().items():
                assert current["image"] == manifest["image"]["id"]
                for field in ("environment", "memory", "fixture_label"):
                    assert current[field] == runtime[service][field]
            # 2.0已有恢复库是本夹具创建，先删除它，再验证本次最新备份可真实恢复。
            restored = "autojobs_restore_" + self.context["marker"]
            command(self.context["sql"], stdin=f'DROP DATABASE "{restored}";')
            self.verify_restored_backup(completed["frozen"])
            assert client.get("/existing/").text == "existing-site"
            assert client.get("/api/original").text == "existing-api"
            self.report.update(
                patch_schema_unchanged=True,
                patch_accounts_tokens_owners_and_all_configuration_preserved=True,
                patch_mcp_delay_update_and_delete=True,
                patch_history_and_backup_preserved=True,
                patch_repeat_idempotent=True,
                patch_shared_services_not_restarted=True,
            )
            self.evidence_record("patch-results.json", self.report)
        return self.report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in (
        "old-bundle-dir",
        "v11-bundle-dir",
        "v2-bundle-dir",
        "bundle-dir",
        "evidence-dir",
    ):
        parser.add_argument("--" + name, required=True, type=Path)
    parser.add_argument("--failure", action="store_true")
    options = parser.parse_args()
    evidence = options.evidence_dir.resolve()
    evidence.mkdir(parents=True, exist_ok=False)
    (evidence / "invocation.json").write_text(
        json.dumps(
            {
                "arguments": [sys.executable, *sys.argv],
                "harness_sha256": hashlib.sha256(
                    Path(__file__).read_bytes()
                ).hexdigest(),
                "manifest_sha256": {
                    name: hashlib.sha256(
                        (path / "manifest.json").read_bytes()
                    ).hexdigest()
                    for name, path in [
                        ("old", options.old_bundle_dir),
                        ("v11", options.v11_bundle_dir),
                        ("v2", options.v2_bundle_dir),
                        ("patch", options.bundle_dir),
                    ]
                },
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    report = verify(
        options.old_bundle_dir.resolve(),
        evidence,
        container_bootstrap=True,
        after_install=lambda context: V201UpgradeFixture(
            context,
            options.v11_bundle_dir.resolve(),
            options.v2_bundle_dir.resolve(),
            options.bundle_dir.resolve(),
            failure=options.failure,
        ).run(),
    )
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
