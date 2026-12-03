"""真实独占现场：共享站点include变更批准升级，不重载或覆盖其他项目。"""

from __future__ import annotations

import argparse
import hashlib
import json
import ssl
import subprocess
import time
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx
from verify_server_installer import command, verify
from verify_v21_upgrade import V21UpgradeFixture


class SharedSiteFixture(V21UpgradeFixture):
    def __init__(self, context: dict[str, Any], paths: dict[str, Path]) -> None:
        super().__init__(context, paths["v11"], paths["v2"], paths["v201"], paths["v21"], migration_failure=False)
        self.recovery_bundle = paths["candidate"]
        self.accepted_sha: str | None = None

    def invoke(self, action: str, *, expected_success: bool) -> dict[str, Any]:
        if self.accepted_sha is None:
            return super().invoke(action, expected_success=expected_success)
        self.number += 1
        arguments = ["docker", "exec", self.runner, "bash", self.new + "/upgrade.sh", action,
                     "--installed-dir", self.old, "--bundle-dir", self.new,
                     "--accept-site-sha256", self.accepted_sha]
        result = subprocess.run(arguments, text=True, encoding="utf-8", capture_output=True, timeout=600, check=False)
        self.record(result, action)
        if result.returncode and self.diagnostics_enabled:
            self.failure_diagnostic(action)
        assert (result.returncode == 0) == expected_success, f"批准升级{action}退出码异常，见第{self.number}次记录"
        return {"code": result.returncode, "stdout": result.stdout, "stderr": result.stderr}

    def worker_pids(self) -> list[str]:
        output = command(["docker", "exec", self.context["nginx"], "sh", "-c",
                          "for p in /proc/[0-9]*/cmdline; do c=$(tr '\\000' ' ' < \"$p\" 2>/dev/null || :); case \"$c\" in 'nginx: worker process'*) printf '%s\\n' \"$p\";; esac; done"])
        workers = sorted(output.splitlines())
        assert workers, "必须真实观察到Nginx worker"
        return workers

    def install_preopen_fault(self) -> None:
        source = (
            "#!/usr/local/bin/python3\nimport os,sys\nfrom pathlib import Path\n"
            f"armed=Path({self.mount + '/shared-site-create-fault-once'!r})\n"
            "if 'create' in sys.argv and armed.exists():\n"
            " armed.unlink()\n print('fixture preopen create transport failure')\n sys.exit(87)\n"
            "os.execv('/usr/local/bin/docker-shared-site-real',['docker']+sys.argv[1:])\n"
        )
        self.host(["python", "-c", ("import sys;from pathlib import Path;p=Path('/usr/local/bin/docker');"
                   "q=Path('/usr/local/bin/docker-shared-site-real');assert not q.exists();p.rename(q);"
                   "p.write_text(sys.stdin.read().replace('\\r\\n','\\n'));p.chmod(0o755)")], stdin=source)
        self.host(["docker", "--version"])
        self.install_failure_diagnostics()

    def configure_shared_changes(self, client: httpx.Client) -> tuple[str, dict[str, str]]:
        self.python(
            "from pathlib import Path\n"
            f"root=Path({self.mount!r})\nsite=root/'conf/site.conf'\n"
            "original=site.read_text()\n"
            "entries={'other-a.inc':'location = /other-a/ { return 200 \\\"other-a\\\"; }\\n',"
            "'other-b.inc':'location = /other-b/ { return 200 \\\"other-b\\\"; }\\n'}\n"
            "for name,text in entries.items(): (root/'conf'/name).write_text(text.replace('\\\\\"','\"'))\n"
            "lines=original.splitlines(True)\n"
            "include=[line for line in lines if 'include /etc/nginx/conf.d/autojobs.locations.inc;' in line]\n"
            "assert len(include)==1\nlines.remove(include[0])\n"
            "lines.insert(1,'include /etc/nginx/conf.d/other-b.inc;\\n'+include[0]+'include /etc/nginx/conf.d/other-a.inc;\\n')\n"
            "site.write_text(''.join(lines))\n"
        )
        old_pids = self.worker_pids()
        command(["docker", "exec", self.context["nginx"], "nginx", "-t"])
        command(["docker", "exec", self.context["nginx"], "nginx", "-s", "reload"])
        for _ in range(50):
            if client.get("/other-a/").text == "other-a" and not set(self.worker_pids()).intersection(old_pids):
                break
            time.sleep(0.1)
        else:
            raise AssertionError("已发布的独立include没有加载")
        # 真实磁盘pending配置，不reload；升级后必须仍未激活。
        self.python(
            "from pathlib import Path\n"
            f"root=Path({self.mount!r})\nsite=root/'conf/site.conf'\n"
            "(root/'conf/other-pending.inc').write_text('location = /other-pending/ { return 200 \"pending-only\"; }\\n')\n"
            "site.write_text(site.read_text().replace('include /etc/nginx/conf.d/other-b.inc;',"
            "'include /etc/nginx/conf.d/other-pending.inc;\\ninclude /etc/nginx/conf.d/other-b.inc;'))\n"
        )
        assert client.get("/other-pending/").status_code == 404
        hashes = json.loads(self.python(
            "import json,hashlib\nfrom pathlib import Path\n"
            f"root=Path({self.mount!r})/'conf'\n"
            "print(json.dumps({p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in root.iterdir() if p.is_file()}))\n"
        ))
        return hashes["site.conf"], hashes

    def run(self) -> dict[str, object]:
        super().run()
        with httpx.Client(base_url=f"https://127.0.0.1:{self.context['port']}",
                          verify=ssl.create_default_context(cafile=str(self.context["ca"])), trust_env=False,
                          timeout=30, headers={"Host": "installer-fixture.invalid", "Origin": "https://installer-fixture.invalid"}) as client:
            def api(method: str, path: str, **kwargs: Any) -> Any:
                response = client.request(method, "/autojobs/api" + path, **kwargs)
                assert response.is_success, f"夹具API {path} HTTP{response.status_code}"
                return response.json()

            login = api("POST", "/auth/login", json={"username": "admin_one", "password": self.context["password"]})
            client.headers["X-CSRF-Token"] = login["csrf_token"]
            task_id = self.seeded["tasks"][0]["id"]
            credential = api("POST", "/api-tokens", json={"name": "shared-site-api", "allowed_task_ids": [task_id], "scopes": ["runs:read", "runs:execute"], "data_scope": "personal", "expires_in_days": 90})
            token_headers = {"Authorization": "Bearer " + credential["token"]}
            mcp_token = api("POST", "/mcp-tokens", json={"name": "shared-site-mcp", "profile": "admin", "data_scope": "platform"})["token"]
            previous = self.journal()
            old_journal_sha = self.python("import hashlib\nfrom pathlib import Path\n" + f"print(hashlib.sha256(Path({self.old + '/.autojobs-upgrade/current.json'!r}).read_bytes()).hexdigest())").strip()
            accepted, site_hashes = self.configure_shared_changes(client)
            original, shared, runtime = self.original_hashes(), self.shared_services(), self.inspect_services()
            pids = self.worker_pids()
            history = self.historical_files()
            before = {path: api("GET", path) for path in ("/accounts", "/tasks", "/api-tokens", "/mcp-tokens", "/notifications/channels")}
            self.select_bundle(self.recovery_bundle, "upgrade-shared-site")
            self.install_preopen_fault()
            self.invoke("check", expected_success=False)
            assert self.journal() == previous and self.worker_pids() == pids
            self.accepted_sha = "0" * 64
            self.invoke("check", expected_success=False)
            assert self.journal() == previous and self.inspect_services() == runtime
            self.accepted_sha = accepted
            # 接纳站点摘要不能放宽.env保护；只在本夹具临时添加注释后精确恢复。
            self.python("import os\nfrom pathlib import Path\n" + f"env=Path({self.old + '/.env.shared'!r}); backup=Path({self.mount + '/env-drift-before'!r})\n"
                        + "assert not backup.exists();backup.write_bytes(env.read_bytes());os.chmod(str(backup),0o600)\n"
                        + "env.write_bytes(env.read_bytes()+b'\\n# fixture temporary drift\\n')")
            try:
                self.invoke("check", expected_success=False)
                assert self.journal() == previous and self.inspect_services() == runtime
            finally:
                self.python("from pathlib import Path\n" + f"env=Path({self.old + '/.env.shared'!r}); backup=Path({self.mount + '/env-drift-before'!r})\n"
                            + "env.write_bytes(backup.read_bytes());backup.unlink()")
            self.invoke("check", expected_success=True)
            assert self.journal() == previous
            self.python("from pathlib import Path\n" + f"Path({self.mount + '/shared-site-create-fault-once'!r}).touch()")
            self.invoke("apply", expected_success=False)
            recovered = self.journal()
            assert recovered["phase"] == "recovered" and not recovered.get("migration_started")
            assert self.original_hashes() == original and self.worker_pids() == pids
            assert self.inspect_services() == runtime
            assert client.get("/other-pending/").status_code == 404
            assert api("GET", "/auth/session")["user"]["username"] == "admin_one"
            # 恢复记录携带本次批准上下文；同一包无flag重试，不再修改历史批准事实。
            self.accepted_sha = None
            self.invoke("check", expected_success=True)
            self.invoke("apply", expected_success=True)
            completed = self.journal()
            assert completed["phase"] == "complete" and not completed.get("migration_started")
            assert completed["source_revision"] == "0005_external_api"
            assert self.original_hashes() == original and self.shared_services() == shared
            assert self.worker_pids() == pids, "批准当前站点不应重载Nginx"
            assert client.get("/other-pending/").status_code == 404
            assert client.get("/other-a/").text == "other-a" and client.get("/other-b/").text == "other-b"
            prior = json.loads(self.python("from pathlib import Path\n" + f"print(Path({completed['previous_journal']!r}).read_text())"))
            assert prior == recovered
            archived = json.loads(self.python("from pathlib import Path\n" + f"print(Path({recovered['previous_journal']!r}).read_text())"))
            assert archived == previous
            assert self.python("import hashlib\nfrom pathlib import Path\n" + f"print(hashlib.sha256(Path({recovered['previous_journal']!r}).read_bytes()).hexdigest())").strip() == old_journal_sha
            current_history = self.historical_files()
            assert all(current_history.get(path) == digest for path, digest in history.items())
            self.select_running_compose(completed)
            self.wait_http(client, 200)
            for path, snapshot in before.items():
                assert api("GET", path) == snapshot
            identity = api("GET", "/agent/self", headers={"Authorization": "Bearer " + self.seeded["device"]["device_token"]})
            assert identity["device_id"] == self.seeded["device"]["device_id"]
            self.rpc(client, mcp_token, "autojobs_get_task", {"task_id": task_id})
            run = client.post(f"/autojobs/api/open/v1/tasks/{task_id}/runs", headers=token_headers, json={"request_id": str(uuid4())})
            assert run.status_code == 202
            api("POST", f"/runs/{run.json()['run_id']}/cancel", json={})
            self.invoke("apply", expected_success=True)
            self.accepted_sha = None
            self.invoke("status", expected_success=True)
            self.invoke("check", expected_success=True)
            assert self.journal() == completed and self.worker_pids() == pids
            restored = "autojobs_restore_" + self.context["marker"]
            command(self.context["sql"], stdin=f'DROP DATABASE "{restored}";')
            self.verify_restored_backup(completed["frozen"])
            actual_hashes = json.loads(self.python("import json,hashlib\nfrom pathlib import Path\n" + f"root=Path({self.mount!r})/'conf'\n" + "print(json.dumps({p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in root.iterdir() if p.is_file()}))"))
            assert actual_hashes == site_hashes and self.shared_services() == shared
            manifest = json.loads((self.recovery_bundle / "manifest.json").read_text("utf-8"))
            for state in self.inspect_services().values():
                assert state["image"] == manifest["image"]["id"]
            self.report.update(shared_site_drift_requires_explicit_hash=True, shared_site_current_files_preserved=True,
                               shared_site_acceptance_does_not_allow_env_drift=True,
                               shared_site_preopen_fault_safely_recovers=True, shared_site_recovered_retries_without_flag=True,
                               shared_site_old_journal_bytes_preserved=True, shared_site_no_reload_worker_pids_preserved=True,
                               shared_site_pending_route_not_published=True, shared_site_credentials_tasks_and_notifications_preserved=True,
                               shared_site_repeat_and_unflagged_status_work=True, shared_site_real_backup_restore_verified=True)
            self.evidence_record("shared-site-results.json", self.report)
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
    (evidence / "invocation.json").write_text(json.dumps({"harness_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(), "manifest_sha256": {name: hashlib.sha256((path / "manifest.json").read_bytes()).hexdigest() for name, path in paths.items()}}, indent=2), encoding="utf-8")
    result = verify(paths["old"], evidence, container_bootstrap=True, after_install=lambda context: SharedSiteFixture(context, paths).run())
    print(json.dumps(result, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
