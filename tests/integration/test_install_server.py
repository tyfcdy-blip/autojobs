"""安装主线的本地文件、进程与回退边界；不访问服务器或真实Docker。"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "config/deploy"))
import install_nginx as nginx  # noqa: E402
import install_runtime as runtime  # noqa: E402
import install_server as installer  # noqa: E402
import install_support as support  # noqa: E402


@pytest.fixture
def bundle(tmp_path: Path) -> Path:
    files = [
        "compose.shared.yml",
        "nginx.shared.conf.template",
        "server-image.tar",
        "frontend/index.html",
        "install.sh",
        "install_server.py",
        "install_support.py",
        "install_runtime.py",
        "install_nginx.py",
        "install_database.py",
    ]
    records = {}
    for name in files:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        content = b"synthetic public fixture"
        path.write_bytes(content)
        records[name] = {
            "size": len(content),
            "sha256": hashlib.sha256(content).hexdigest(),
        }
    (tmp_path / "manifest.json").write_text(
        json.dumps(
            {
                "format_version": 1,
                "files": records,
                "image": {"platform": "linux/amd64", "tag": "autojobs:test"},
            }
        )
    )
    return tmp_path


def test_verified_bundle_and_tampered_file(bundle: Path) -> None:
    assert support.verify_bundle(bundle)["image"]["tag"] == "autojobs:test"
    (bundle / "install.sh").write_text("tampered")
    with pytest.raises(support.InstallError, match="不一致"):
        support.verify_bundle(bundle)


@pytest.mark.parametrize(
    "name",
    ["../outside", "/absolute", "folder/../outside", "folder\\outside", "folder//file"],
)
def test_manifest_cannot_escape_root(bundle: Path, name: str) -> None:
    path = bundle / "manifest.json"
    content = json.loads(path.read_text())
    content["files"][name] = {"sha256": "a" * 64, "size": 0}
    path.write_text(json.dumps(content))
    with pytest.raises(support.InstallError, match="非法路径"):
        support.verify_bundle(bundle)


@pytest.mark.parametrize(
    "payload", [[], None, {"format_version": 1, "files": []}, {"format_version": 2}]
)
def test_invalid_manifest_is_safe_error(bundle: Path, payload: object) -> None:
    (bundle / "manifest.json").write_text(json.dumps(payload))
    with pytest.raises(support.InstallError):
        support.verify_bundle(bundle)


def test_atomic_write_failure_keeps_previous_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "original.conf"
    target.write_bytes(b"existing project")

    def reject(*args):
        raise OSError("synthetic replace failure")

    monkeypatch.setattr(support.os, "replace", reject)
    with pytest.raises(OSError):
        support.atomic_write(target, b"candidate")
    assert target.read_bytes() == b"existing project"
    assert list(tmp_path.iterdir()) == [target]


def test_run_redacts_failures_and_ignores_shell_compose_overrides(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("AUTOJOBS_DATABASE_URL", "outside-override")
    monkeypatch.setenv("COMPOSE_PROJECT_NAME", "other-project")
    monkeypatch.setenv("DOCKER_CONTEXT", "remote-production")
    monkeypatch.setenv("DOCKER_HOST", "tcp://outside:2375")

    def process(args, **kwargs):
        assert "AUTOJOBS_DATABASE_URL" not in kwargs["env"]
        assert "COMPOSE_PROJECT_NAME" not in kwargs["env"]
        assert "DOCKER_CONTEXT" not in kwargs["env"]
        assert "DOCKER_HOST" not in kwargs["env"]
        assert args[:2] == ["docker", "--host=unix:///var/run/docker.sock"]
        assert kwargs["env"]["PGPASSWORD"] == "SYNTHETIC_SECRET"
        assert "SYNTHETIC_SECRET" not in repr(args)
        return subprocess.CompletedProcess(
            args, 7, "SYNTHETIC_SECRET", "SYNTHETIC_SECRET"
        )

    monkeypatch.setattr(support.subprocess, "run", process)
    with pytest.raises(support.InstallError) as caught:
        support.run(
            ["docker", "exec", "fixture"], env={"PGPASSWORD": "SYNTHETIC_SECRET"}
        )
    assert "SYNTHETIC_SECRET" not in str(caught.value)


@pytest.mark.parametrize(
    "failure", [OSError("private"), subprocess.TimeoutExpired("docker", 1)]
)
def test_run_process_failure_has_safe_boundary(
    monkeypatch: pytest.MonkeyPatch, failure: Exception
) -> None:
    def process(*args, **kwargs):
        raise failure

    monkeypatch.setattr(support.subprocess, "run", process)
    with pytest.raises(support.InstallError, match="不可用或超时"):
        support.run(["docker"])


def test_mount_mapping_uses_longest_prefix(tmp_path: Path) -> None:
    mounts = [
        {
            "Type": "bind",
            "Source": str(tmp_path / "general"),
            "Destination": "/etc/nginx",
        },
        {
            "Type": "bind",
            "Source": str(tmp_path / "specific"),
            "Destination": "/etc/nginx/conf.d",
        },
    ]
    assert (
        support.mapped_path("/etc/nginx/conf.d/site.conf", mounts)
        == tmp_path / "specific/site.conf"
    )
    with pytest.raises(support.InstallError, match="对应"):
        support.mapped_path("/unmapped", mounts)
    mounts[1]["Type"] = "volume"
    with pytest.raises(support.InstallError, match="bind"):
        support.mapped_path("/etc/nginx/conf.d/site.conf", mounts)


@pytest.mark.parametrize(
    "url",
    [
        "http://example.test/autojobs/",
        "https://name:pass@example.test/autojobs/",
        "https://example.test/other/",
        "https://example.test/autojobs/?query=x",
        "https://example.test/autojobs/#x",
        "https://example.test/autojobs/ ",
    ],
)
def test_invalid_public_url_rejected(url: str) -> None:
    arguments = argparse.Namespace(
        nginx_container="nginx",
        postgres_container="postgres",
        proxy_network="proxy",
        database_network="database",
        project_name="autojobs",
        public_url=url,
    )
    with pytest.raises(support.InstallError):
        installer.settings(arguments)


@pytest.fixture
def nginx_layout(tmp_path: Path):
    site = tmp_path / "site.conf"
    site.write_text(
        'server { listen 443 ssl; server_name ai.muyaju.net; location /old/ { return 200 "old"; } }\n',
        encoding="utf-8",
    )
    (tmp_path / installer.STATE_DIR).mkdir()
    (tmp_path / "nginx.shared.conf.template").write_text(
        'location /autojobs/ { alias "__AUTOJOBS_HTML_ROOT__/"; }', encoding="utf-8"
    )
    layout = {
        "site": site,
        "snippet": tmp_path / "autojobs.locations.inc",
        "change": nginx.patch_site(site.read_bytes().decode()),
    }
    state = {"installation_id": "a" * 32}
    configured = {"nginx_container": "fixture"}
    return tmp_path, layout, state, configured


@pytest.mark.parametrize("failing_call", [1, 2])
def test_nginx_check_or_reload_failure_restores_original(
    nginx_layout, monkeypatch: pytest.MonkeyPatch, failing_call: int
) -> None:
    folder, layout, state, configured = nginx_layout
    original = layout["site"].read_bytes()
    calls = []

    def command(args, **kwargs):
        calls.append(args)
        if len(calls) == failing_call:
            raise support.InstallError("synthetic failure")
        return ""

    monkeypatch.setattr(installer, "run", command)
    checkpoints = []
    with pytest.raises(support.InstallError, match="已恢复"):
        installer.apply_nginx(
            folder, configured, state, layout, lambda: checkpoints.append(True)
        )
    assert checkpoints == [True]
    assert layout["site"].read_bytes() == original
    assert not layout["snippet"].exists()
    assert (folder / installer.STATE_DIR / "site.before").read_bytes() == original
    assert calls[-1][-2:] == ["-s", "reload"]


@pytest.mark.parametrize("modified", ["site", "snippet", "backup"])
def test_rollback_refuses_modified_files(
    nginx_layout, monkeypatch: pytest.MonkeyPatch, modified: str
) -> None:
    folder, layout, state, configured = nginx_layout
    monkeypatch.setattr(installer, "run", lambda *args, **kwargs: "")
    installer.apply_nginx(folder, configured, state, layout, lambda: None)
    target = (
        folder / installer.STATE_DIR / "site.before"
        if modified == "backup"
        else layout[modified]
    )
    target.write_text("later administrator change", encoding="utf-8")
    before_site, before_snippet = (
        layout["site"].read_bytes(),
        layout["snippet"].read_bytes(),
    )
    with pytest.raises(support.InstallError):
        installer.restore_nginx(folder, configured, state)
    assert layout["site"].read_bytes() == before_site
    assert layout["snippet"].read_bytes() == before_snippet


def test_nginx_repeated_apply_has_one_include(
    nginx_layout, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder, layout, state, configured = nginx_layout
    monkeypatch.setattr(installer, "run", lambda *args, **kwargs: "")
    installer.apply_nginx(folder, configured, state, layout, lambda: None)
    layout["change"] = nginx.patch_site(layout["site"].read_text())
    installer.apply_nginx(folder, configured, state, layout, lambda: None)
    assert layout["site"].read_text().count(installer.INCLUDE) == 1
    installer.restore_nginx(folder, configured, state)
    assert installer.INCLUDE not in layout["site"].read_text()


def test_change_between_preflight_and_backup_is_not_overwritten(
    nginx_layout, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder, layout, state, configured = nginx_layout
    monkeypatch.setattr(
        installer, "run", lambda *args, **kwargs: pytest.fail("must not reload")
    )
    layout["site"].write_bytes(b"later administrator change")
    with pytest.raises(support.InstallError, match="预检后"):
        installer.apply_nginx(folder, configured, state, layout, lambda: None)
    assert layout["site"].read_bytes() == b"later administrator change"
    assert not layout["snippet"].exists()
    assert not (folder / installer.STATE_DIR / "site.before").exists()


def test_changed_environment_cannot_redirect_start_or_rollback(tmp_path: Path) -> None:
    configured = {
        "public_url": "https://example.test/autojobs/",
        "proxy_network": "proxy",
        "database_network": "db",
        "postgres_container": "postgres",
    }
    state = {"database_password": "SYNTHETIC", "notification_key": "SYNTHETIC"}
    manifest = {"image": {"tag": "autojobs:test"}}
    path = tmp_path / ".env.shared"
    path.write_text("AUTOJOBS_DATABASE_URL=other-database")
    with pytest.raises(support.InstallError, match="其他数据库"):
        installer.validate_environment(tmp_path, configured, state, manifest, True)
    path.unlink()
    with pytest.raises(support.InstallError, match="缺失"):
        installer.validate_environment(tmp_path, configured, state, manifest, True)


def test_existing_accounts_do_not_prompt_or_reset(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls = []

    def command(args, **kwargs):
        calls.append(json.loads(kwargs["input_text"]))
        return '{"exists":true}'

    monkeypatch.setattr(runtime, "run", command)
    monkeypatch.setattr(
        runtime.getpass, "getpass", lambda *args: pytest.fail("must not ask password")
    )
    runtime.create_accounts(["docker", "compose"])
    assert calls == [{"username": "admin_one"}, {"username": "admin_two"}]


def test_plaintext_password_never_enters_process_arguments(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    payloads = []

    def command(args, **kwargs):
        assert "SYNTHETIC_PASSWORD_123" not in repr(args)
        payloads.append(json.loads(kwargs["input_text"]))
        return '{"exists":false}'

    monkeypatch.setattr(runtime, "run", command)
    monkeypatch.setattr(
        runtime.getpass, "getpass", lambda *args: "SYNTHETIC_PASSWORD_123"
    )
    runtime.create_accounts(["docker", "compose"])
    assert len([payload for payload in payloads if "password" in payload]) == 2


def test_single_file_bind_is_rejected_for_site_and_fragment(tmp_path: Path) -> None:
    mounted_file = tmp_path / "site.conf"
    mounted_file.write_text("original")
    for destination in ("/etc/nginx/conf.d/site.conf", installer.INCLUDE):
        with pytest.raises(support.InstallError, match="单文件"):
            support.mapped_path(
                destination,
                [
                    {
                        "Type": "bind",
                        "Source": str(mounted_file),
                        "Destination": destination,
                    }
                ],
                directory_mount=True,
            )


@pytest.mark.parametrize("refusal_check", [1, 2])
def test_rollback_idle_refusal_keeps_original_services(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, refusal_check: int
) -> None:
    calls = []
    checks = 0

    def idle(compose):
        nonlocal checks
        checks += 1
        if checks == refusal_check:
            raise support.InstallError("仍有活动")

    def command(args, **kwargs):
        calls.append(args)
        if "ps" in args:
            return "autojobs-api\nautojobs-control\n"
        return ""

    monkeypatch.setattr(installer, "require_idle", idle)
    monkeypatch.setattr(installer, "run", command)
    monkeypatch.setattr(
        installer, "restore_nginx", lambda *args: pytest.fail("must not change nginx")
    )
    with pytest.raises(support.InstallError, match="仍有活动"):
        installer.rollback_services(tmp_path, {"project_name": "fixture"}, {})
    if refusal_check == 1:
        assert calls == []
    else:
        assert calls[-1][-4:] == ["up", "-d", "autojobs-api", "autojobs-control"]


def test_failed_service_restore_is_explicit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(installer, "require_idle", lambda *args: None)

    def restore(*args):
        raise support.InstallError("config changed")

    monkeypatch.setattr(installer, "restore_nginx", restore)

    def command(args, **kwargs):
        if "ps" in args:
            return "autojobs-api\n"
        if "up" in args:
            raise support.InstallError("docker unavailable")
        return ""

    monkeypatch.setattr(installer, "run", command)
    with pytest.raises(support.InstallError, match="原服务恢复失败"):
        installer.rollback_services(tmp_path, {"project_name": "fixture"}, {})


@pytest.mark.parametrize("phase", ["prepared", "rolled_back", "installed", "started"])
def test_every_resume_phase_checks_resource_ownership(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, phase: str
) -> None:
    checked = []

    def refuse(folder, configured, state):
        checked.append(state["phase"])
        raise support.InstallError("belongs to another installation")

    monkeypatch.setattr(installer, "verify_resource_ownership", refuse)
    monkeypatch.setattr(
        installer, "run", lambda *args, **kwargs: pytest.fail("must not run mutations")
    )
    with pytest.raises(support.InstallError, match="another installation"):
        installer.install(tmp_path, {}, {"phase": phase}, {}, {}, "postgres")
    assert checked == [phase]


@pytest.mark.parametrize("directory_member", ["manifest.json", "config.json"])
def test_image_archive_directory_cannot_act_as_json(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, directory_member: str
) -> None:
    with tarfile.open(tmp_path / "server-image.tar", "w") as archive:
        if directory_member == "config.json":
            payload = json.dumps(
                [{"RepoTags": ["autojobs:test"], "Config": "config.json"}]
            ).encode()
            entry = tarfile.TarInfo("manifest.json")
            entry.size = len(payload)
            archive.addfile(entry, io.BytesIO(payload))
        directory = tarfile.TarInfo(directory_member)
        directory.type = tarfile.DIRTYPE
        archive.addfile(directory)
    monkeypatch.setattr(
        support,
        "run",
        lambda *args: pytest.fail("invalid archive must not reach Docker"),
    )
    with pytest.raises(support.InstallError, match="不是普通文件"):
        support.verify_loaded_image(tmp_path, "autojobs:test")
