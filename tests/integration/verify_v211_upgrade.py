"""隔离Docker中真实2.1.0已有API凭据/调用→2.1.1同schema升级；不访问验收或生产库。"""

from __future__ import annotations

import argparse
import hashlib
import json
import ssl
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx
from verify_server_installer import command, verify
from verify_v21_upgrade import V21UpgradeFixture


class V211UpgradeFixture(V21UpgradeFixture):
    def __init__(self, context: dict[str, Any], paths: dict[str, Path]) -> None:
        super().__init__(context, paths["v11"], paths["v2"], paths["v201"], paths["v21"], migration_failure=False)
        self.v211 = paths["candidate"]

    def run(self) -> dict[str, object]:
        super().run()
        with httpx.Client(
            base_url=f"https://127.0.0.1:{self.context['port']}",
            verify=ssl.create_default_context(cafile=str(self.context["ca"])),
            trust_env=False, timeout=30,
            headers={"Host": "installer-fixture.invalid", "Origin": "https://installer-fixture.invalid"},
        ) as client:
            def api(method: str, path: str, **kwargs: Any) -> Any:
                response = client.request(method, "/autojobs/api" + path, **kwargs)
                assert response.is_success, f"夹具API {path} HTTP{response.status_code}"
                return response.json()

            session = api("POST", "/auth/login", json={"username": "admin_one", "password": self.context["password"]})
            client.headers["X-CSRF-Token"] = session["csrf_token"]
            task_id = self.seeded["tasks"][0]["id"]
            credential = api("POST", "/api-tokens", json={"name": "v211-preserved-api", "allowed_task_ids": [task_id], "scopes": ["runs:read", "runs:execute"], "data_scope": "personal", "expires_in_days": 90})
            token_headers = {"Authorization": "Bearer " + credential["token"]}
            mcp_token = api("POST", "/mcp-tokens", json={"name": "v211-preserved-mcp", "profile": "admin", "data_scope": "platform"})["token"]
            submitted = client.post(f"/autojobs/api/open/v1/tasks/{task_id}/runs", headers=token_headers, json={"request_id": str(uuid4())})
            assert submitted.status_code == 202
            run_id = submitted.json()["run_id"]
            api("POST", f"/runs/{run_id}/cancel", json={})
            before = {path: api("GET", path) for path in ("/accounts", "/tasks", "/api-tokens", "/mcp-tokens", "/notifications/channels")}
            original, shared, runtime, acl = self.original_hashes(), self.shared_services(), self.inspect_services(), self.application_acl()
            previous, history = self.journal(), self.historical_files()
            self.select_bundle(self.v211, "upgrade-v211")
            self.install_failure_diagnostics()
            self.invoke("check", expected_success=True)
            self.invoke("apply", expected_success=True)
            completed = self.journal()
            assert completed["phase"] == "complete"
            assert completed["source_revision"] == "0005_external_api"
            assert not completed.get("migration_started"), "同schema不应执行DDL迁移"
            assert completed["old_override"] == previous["candidate_override"]
            assert self.original_hashes() == original and self.shared_services() == shared
            assert self.application_acl() == acl
            current_history = self.historical_files()
            assert all(current_history.get(path) == digest for path, digest in history.items())
            self.select_running_compose(completed)
            self.wait_http(client, 200)
            for path, snapshot in before.items():
                assert api("GET", path) == snapshot, path
            identity = api("GET", "/agent/self", headers={"Authorization": "Bearer " + self.seeded["device"]["device_token"]})
            assert identity["device_id"] == self.seeded["device"]["device_id"]
            self.rpc(client, mcp_token, "autojobs_get_task", {"task_id": task_id})
            historical = client.get(f"/autojobs/api/open/v1/runs/{run_id}/result", headers=token_headers)
            assert historical.status_code == 200 and historical.json()["state"] == "cancelled"
            fresh = client.post(f"/autojobs/api/open/v1/tasks/{task_id}/runs", headers=token_headers, json={"request_id": str(uuid4())})
            assert fresh.status_code == 202 and fresh.json()["source"] == "api"
            api("POST", f"/runs/{fresh.json()['run_id']}/cancel", json={})
            catalog_response = client.get("/autojobs/documents/catalog.json")
            assert catalog_response.status_code == 200
            catalog = catalog_response.json()
            assert catalog["version"] == "2.1.1"
            for entry in catalog["items"]:
                response = client.get("/autojobs/documents/" + entry["filename"])
                assert response.status_code == 200 and len(response.content) == entry["size_bytes"]
                assert hashlib.sha256(response.content).hexdigest() == entry["sha256"]
            index = client.get("/autojobs/").text
            assert "/autojobs/assets/" in index and "/autojobs/autojobs/" not in index
            for name in ("favicon-32.png", "favicon-192.png", "autojobs-mark.png"):
                response = client.get("/autojobs/brand/" + name)
                assert response.status_code == 200 and response.content.startswith(b"\x89PNG\r\n\x1a\n")
            self.invoke("apply", expected_success=True)
            self.invoke("status", expected_success=True)
            assert self.journal() == completed
            restored = "autojobs_restore_" + self.context["marker"]
            command(self.context["sql"], stdin=f'DROP DATABASE "{restored}";')
            self.verify_restored_backup(completed["frozen"])
            assert client.get("/existing/").text == "existing-site"
            assert client.get("/api/original").text == "existing-api"
            assert self.shared_services() == shared
            manifest = json.loads((self.v211 / "manifest.json").read_text("utf-8"))
            for service, current in self.inspect_services().items():
                assert current["image"] == manifest["image"]["id"]
                for field in ("environment", "memory", "fixture_label"):
                    assert current[field] == runtime[service][field]
            self.report.update(v211_same_schema_without_migration=True, v211_existing_session_accounts_tasks_channels_tokens_preserved=True,
                               v211_old_api_and_mcp_tokens_work=True, v211_device_identity_preserved=True,
                               v211_static_documents_brand_prefix_verified=True, v211_repeat_idempotent=True,
                               v211_backup_restored_verified=True, v211_shared_services_not_restarted=True)
            self.evidence_record("v211-results.json", self.report)
        return self.report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("old", "v11", "v2", "v201", "v21", "candidate"):
        parser.add_argument("--" + name + "-bundle-dir", required=True, type=Path)
    parser.add_argument("--evidence-dir", required=True, type=Path)
    options = parser.parse_args()
    paths = {name: getattr(options, name + "_bundle_dir").resolve(strict=True) for name in ("old", "v11", "v2", "v201", "v21", "candidate")}
    evidence = options.evidence_dir.resolve()
    evidence.mkdir(parents=True, exist_ok=False)
    (evidence / "invocation.json").write_text(json.dumps({"harness_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        "manifest_sha256": {name: hashlib.sha256((path / "manifest.json").read_bytes()).hexdigest() for name, path in paths.items()}}, indent=2), encoding="utf-8")
    result = verify(paths["old"], evidence, container_bootstrap=True, after_install=lambda context: V211UpgradeFixture(context, paths).run())
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
