"""升级器计划：真实文件/JSON/进程边界单测；Docker、PG及故障回退另由隔离夹具验证。

覆盖3.6语法、秘密脱敏、路径拒绝、完整设置比较、运行漂移、配置引用拒绝、
原子文件/备份保留、旧入口保护、成功幂等、发布后数据库变化阻止回退。
Mock只隔离Docker/HTTP边界，不伪造端到端升级结果。
"""

from __future__ import annotations

import ast
import copy
import hashlib
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "config/deploy"))
import upgrade_server as upgrade
import upgrade_support as support


@pytest.mark.parametrize("name", ["upgrade_server.py", "upgrade_support.py"])
def test_python36_syntax(name):
    ast.parse(
        (ROOT / "config/deploy" / name).read_text("utf-8"), feature_version=(3, 6)
    )


def test_run_hides_secret_failure():
    with pytest.raises(support.UpgradeError) as error:
        support.run(
            [
                sys.executable,
                "-c",
                "import sys;print('fixture-private-password',file=sys.stderr);sys.exit(7)",
            ]
        )
    assert "fixture-private-password" not in str(error.value)
    assert "7" in str(error.value)


def test_atomic_preserves_file_bytes(tmp_path):
    path = tmp_path / "settings"
    path.write_bytes(b"old")
    support.atomic(path, b"unknown_setting=unchanged\nsecret=synthetic\n")
    assert path.read_bytes() == b"unknown_setting=unchanged\nsecret=synthetic\n"
    assert list(tmp_path.iterdir()) == [path]


@pytest.mark.parametrize("name", ["bad,comma", "bad\nline", "bad\rline"])
def test_unsafe_path_rejected(tmp_path, name):
    with pytest.raises(support.UpgradeError):
        support.safe_target(tmp_path / name)


def test_snapshot_includes_every_compatibility_surface():
    before = {key: {"synthetic": 1} for key in support.SNAPSHOT_KEYS}
    after = {**before, "validation": {"tasks": 2}}
    assert support.same_snapshot(before, after)
    for key in support.SNAPSHOT_KEYS:
        changed = {**after, key: {"synthetic": 2}}
        assert not support.same_snapshot(before, changed), key


def test_identity_rejects_other_project_database():
    valid = {
        "identity": {
            "database": "autojobs",
            "user": "autojobs",
            "schema": "public",
            "comment": "autojobs-install:fixture",
        },
        "revision": [support.SOURCE_REVISION],
    }
    support.identity(valid, "fixture")
    for key in valid["identity"]:
        altered = copy.deepcopy(valid)
        altered["identity"][key] = "other"
        with pytest.raises(support.UpgradeError):
            support.identity(altered, "fixture")


@pytest.fixture
def container(tmp_path, monkeypatch):
    folder = str(tmp_path)
    monkeypatch.setattr(
        support,
        "network_identity",
        lambda reference: {"id": "a" * 64, "name": "private"},
    )
    return {
        "Config": {
            "Labels": {
                "com.docker.compose.project": "fixture",
                "com.docker.compose.service": "autojobs-api",
                "com.docker.compose.project.working_dir": folder,
                "com.docker.compose.project.config_files": folder
                + "/compose.shared.yml",
                "custom-label": "keep",
            },
            "Env": ["AUTOJOBS_DATABASE_URL=synthetic", "CUSTOM=keep"],
            "Image": "autojobs:old",
            "Cmd": ["serve"],
        },
        "State": {"Running": True},
        "HostConfig": {
            "Memory": 268435456,
            "MemorySwap": 536870912,
            "ReadonlyRootfs": True,
            "RestartPolicy": {"Name": "unless-stopped", "MaximumRetryCount": 0},
        },
        "Mounts": [],
        "NetworkSettings": {
            "Networks": {
                "private": {
                    "NetworkID": "a" * 64,
                    "Aliases": ["autojobs-api"],
                    "IPAddress": "127.0.0.2",
                }
            }
        },
    }


def definition():
    return {
        "image": "autojobs:old",
        "environment": {"AUTOJOBS_DATABASE_URL": "synthetic", "CUSTOM": "keep"},
        "mem_limit": "268435456",
        "read_only": True,
        "restart": "unless-stopped",
    }


def test_custom_environment_and_resources_preserved(tmp_path, container):
    support.validate_container(
        container,
        "autojobs-api",
        tmp_path,
        {"project_name": "fixture"},
        definition(),
        [str(tmp_path) + "/compose.shared.yml"],
    )


@pytest.mark.parametrize(
    "mutation",
    ["environment", "resource", "config_file", "image", "readonly", "restart"],
)
def test_running_drift_rejected(tmp_path, container, mutation):
    if mutation == "environment":
        container["Config"]["Env"].append("AUTOJOBS_UNREGISTERED=keep")
    elif mutation == "resource":
        container["HostConfig"]["Memory"] = 8
    elif mutation == "config_file":
        container["Config"]["Labels"]["com.docker.compose.project.config_files"] += (
            ",other.yml"
        )
    elif mutation == "image":
        container["Config"]["Image"] = "wrong"
    elif mutation == "readonly":
        container["HostConfig"]["ReadonlyRootfs"] = False
    elif mutation == "restart":
        container["HostConfig"]["RestartPolicy"]["Name"] = "always"
    with pytest.raises(support.UpgradeError):
        support.validate_container(
            container,
            "autojobs-api",
            tmp_path,
            {"project_name": "fixture"},
            definition(),
            [str(tmp_path) + "/compose.shared.yml"],
        )


def test_only_dynamic_container_changes_allowed(container):
    after = copy.deepcopy(container)
    after["Config"]["Image"] = "autojobs:new"
    after["Config"]["Hostname"] = "new-id"
    after["Config"]["Labels"]["com.docker.compose.config-hash"] = "new"
    after["NetworkSettings"]["Networks"]["private"]["IPAddress"] = "127.0.0.3"
    support.ensure_runtime_preserved(container, after)
    for section in ("HostConfig", "Mounts"):
        altered = copy.deepcopy(after)
        altered[section] = {"changed": True}
        with pytest.raises(support.UpgradeError):
            support.ensure_runtime_preserved(container, altered)
    after["Config"]["Labels"]["custom-label"] = "lost"
    with pytest.raises(support.UpgradeError):
        support.ensure_runtime_preserved(container, after)


@pytest.mark.parametrize("before_value,after_value", [(None, False), (False, None)])
def test_oom_default_expansion_preserved(container, before_value, after_value):
    container["HostConfig"]["OomKillDisable"] = before_value
    after = copy.deepcopy(container)
    after["HostConfig"]["OomKillDisable"] = after_value
    support.ensure_runtime_preserved(container, after)
    assert container["HostConfig"]["OomKillDisable"] is before_value
    assert after["HostConfig"]["OomKillDisable"] is after_value


@pytest.mark.parametrize(
    "before_value,after_value",
    [(True, False), (True, None), (False, True), (None, True)],
)
def test_explicit_oom_policy_change_rejected(container, before_value, after_value):
    container["HostConfig"]["OomKillDisable"] = before_value
    after = copy.deepcopy(container)
    after["HostConfig"]["OomKillDisable"] = after_value
    with pytest.raises(support.UpgradeError):
        support.ensure_runtime_preserved(container, after)


def test_created_external_network_id_and_started_name_are_equivalent(container):
    after = copy.deepcopy(container)
    endpoint = after["NetworkSettings"]["Networks"].pop("private")
    endpoint["NetworkID"] = ""
    after["NetworkSettings"]["Networks"]["a" * 64] = endpoint
    support.ensure_runtime_preserved(container, after)


def test_created_external_network_name_without_attached_id_is_equivalent(container):
    after = copy.deepcopy(container)
    after["NetworkSettings"]["Networks"]["private"]["NetworkID"] = ""
    support.ensure_runtime_preserved(container, after)


@pytest.mark.parametrize(
    "field", ["Aliases", "IPAMConfig", "Links", "DriverOpts", "GwPriority"]
)
def test_external_network_configuration_change_rejected(container, field):
    after = copy.deepcopy(container)
    after["NetworkSettings"]["Networks"]["private"][field] = "changed"
    with pytest.raises(support.UpgradeError):
        support.ensure_runtime_preserved(container, after)


def test_same_network_name_with_replaced_identity_rejected(container, monkeypatch):
    after = copy.deepcopy(container)
    after["NetworkSettings"]["Networks"]["private"]["NetworkID"] = ""
    monkeypatch.setattr(
        support,
        "network_identity",
        lambda reference: {
            "id": reference if len(reference) == 64 else "b" * 64,
            "name": "private",
        },
    )
    with pytest.raises(support.UpgradeError):
        support.ensure_runtime_preserved(container, after)


@pytest.mark.parametrize("invalid", ["mismatched_id", "mismatched_name", "duplicate"])
def test_external_network_identity_must_be_unambiguous(container, invalid):
    after = copy.deepcopy(container)
    networks = after["NetworkSettings"]["Networks"]
    if invalid == "mismatched_id":
        networks["private"]["NetworkID"] = "b" * 64
    elif invalid == "mismatched_name":
        networks["unrelated"] = networks.pop("private")
    else:
        networks["a" * 64] = copy.deepcopy(networks["private"])
    with pytest.raises(support.UpgradeError):
        support.ensure_runtime_preserved(container, after)


def test_network_identity_uses_explicit_docker_network_inspect(monkeypatch):
    calls = []

    def execute(command):
        calls.append(command)
        return json.dumps([{"Id": "a" * 64, "Name": "external-proxy"}])

    monkeypatch.setattr(support, "run", execute)
    assert support.network_identity("external-proxy") == {
        "id": "a" * 64,
        "name": "external-proxy",
    }
    assert calls == [support.DOCKER + ["network", "inspect", "external-proxy"]]


@pytest.mark.parametrize(
    "records", [[], [{"Id": "bad", "Name": "proxy"}], [{"Id": "a" * 64}], [None]]
)
def test_network_identity_rejects_invalid_inspect(monkeypatch, records):
    monkeypatch.setattr(support, "run", lambda command: json.dumps(records))
    with pytest.raises(support.UpgradeError):
        support.network_identity("external-proxy")


def test_missing_network_never_falls_back_to_matching_names(monkeypatch):
    def unavailable(command):
        raise support.UpgradeError("升级命令执行失败（退出码 1）；原始响应已隐藏。")

    monkeypatch.setattr(support, "run", unavailable)
    with pytest.raises(support.UpgradeError, match="退出码 1"):
        support.network_identity("external-proxy")


@pytest.mark.parametrize(
    "keyword", ["env_file", "include", "extends", "configs", "secrets"]
)
def test_external_configs_require_explicit_backup_plan(tmp_path, keyword):
    (tmp_path / "compose.shared.yml").write_text(
        f"services:\n  api:\n    {keyword}: hidden.yml\n"
    )
    with pytest.raises(support.UpgradeError):
        support.reject_external_configuration(
            tmp_path,
            {
                "services": {
                    service: {"pull_policy": "never"} for service in support.SERVICES
                }
            },
        )


def test_assets_never_overwrite_original(tmp_path):
    bundle, frontend = tmp_path / "candidate", tmp_path / "frontend"
    (bundle / "frontend/assets").mkdir(parents=True)
    (frontend / "assets").mkdir(parents=True)
    original = frontend / "assets/existing.js"
    original.write_bytes(b"old-content")
    (bundle / "frontend/assets/existing.js").write_bytes(b"new-content")
    manifest = {
        "files": {
            "frontend/assets/existing.js": {
                "sha256": hashlib.sha256(b"new-content").hexdigest()
            }
        }
    }
    with pytest.raises(support.UpgradeError):
        support.prepare_assets(bundle, manifest, frontend)
    assert original.read_bytes() == b"old-content"


def test_nested_new_assets_have_public_directory_modes(tmp_path, monkeypatch):
    bundle, frontend = tmp_path / "candidate", tmp_path / "frontend"
    (bundle / "frontend/new/nested").mkdir(parents=True)
    frontend.mkdir()
    (bundle / "frontend/new/nested/a.js").write_bytes(b"fixture")
    manifest = {
        "files": {
            "frontend/new/nested/a.js": {
                "sha256": hashlib.sha256(b"fixture").hexdigest()
            }
        }
    }
    changed = []
    original = support.os.chmod

    def chmod(path, mode):
        changed.append((Path(path).name, mode))
        original(path, mode)

    monkeypatch.setattr(support.os, "chmod", chmod)
    support.prepare_assets(bundle, manifest, frontend)
    assert ("new", 0o755) in changed and ("nested", 0o755) in changed
    assert (frontend / "new/nested/a.js").read_bytes() == b"fixture"


def test_legacy_launchers_guarded_without_changing_configuration(tmp_path):
    installed, bundle = tmp_path / "installed", tmp_path / "new package"
    (installed / ".autojobs-upgrade").mkdir(parents=True)
    bundle.mkdir()
    record = {"files": {}}
    for name in ("install.sh", "install-container.sh"):
        path = installed / name
        path.write_bytes(b"original")
        record["files"][str(path)] = {"sha256": support.sha(path), "mode": 0o644}
    upgrade.install_guards(installed, bundle, record)
    upgrade.verify_guards(record)
    for name in ("install.sh", "install-container.sh"):
        content = (installed / name).read_text("utf-8")
        assert '"${1:-}" = status' in content
        assert "exit 2" in content
        assert "exec bash" in content
    assert (
        json.loads((installed / ".autojobs-upgrade/current.json").read_text("utf-8"))[
            "guards"
        ]
        == record["guards"]
    )


def test_successful_apply_is_idempotent_before_activity_checks(tmp_path, monkeypatch):
    manifest = tmp_path / "manifest.json"
    manifest.write_text("{}")
    previous = {"phase": "complete", "bundle_sha256": support.sha(manifest)}
    seen = []
    monkeypatch.setattr(upgrade, "verify_payload", lambda path: seen.append("verify"))
    monkeypatch.setattr(upgrade, "status", lambda *args: seen.append("status"))
    monkeypatch.setattr(
        upgrade, "check", lambda *args: pytest.fail("不应重新检查活动任务")
    )
    upgrade.apply(tmp_path, tmp_path, previous)
    assert seen == ["verify", "status"]


def test_pre_freeze_failure_does_not_stop_original_services(tmp_path, monkeypatch):
    (tmp_path / ".autojobs-upgrade").mkdir()
    record = {"phase": "backed_up", "protected": {}}
    monkeypatch.setattr(upgrade, "stop", lambda *args: pytest.fail("不应停止原服务"))
    upgrade.restore_program(tmp_path, tmp_path, record)
    assert record["phase"] == "recovered"


def test_post_open_database_change_blocks_rollback(tmp_path, monkeypatch):
    (tmp_path / ".autojobs-upgrade").mkdir()
    (tmp_path / "upgrade_probe.py").write_text("read-only fixture")
    record = {
        "phase": "api_open",
        "protected": {},
        "settings": {},
        "candidate_override": str(tmp_path / "override"),
        "candidate_image_id": "sha256:verified",
        "frozen": {"tables": {"old": 1}},
    }
    stopped = []
    monkeypatch.setattr(upgrade, "compose", lambda *args: ["fixture"])
    monkeypatch.setattr(upgrade, "stop", lambda command: stopped.append(command))
    monkeypatch.setattr(
        upgrade, "probe", lambda *args, **kwargs: {"tables": {"new": 2}}
    )
    with pytest.raises(support.UpgradeError, match="数据库已有变化"):
        upgrade.restore_program(tmp_path, tmp_path, record)
    assert stopped == [["fixture"]]
    assert record["phase"] == "recovery_blocked"


@pytest.mark.parametrize("phase", ["complete", "recovered"])
def test_completed_upgrade_cannot_blindly_rollback(tmp_path, phase):
    with pytest.raises(support.UpgradeError):
        upgrade.restore_program(tmp_path, tmp_path, {"phase": phase})


def test_dump_password_uses_stdin_only(tmp_path, monkeypatch):
    calls = []

    def fake_run(arguments, **kwargs):
        calls.append((arguments, kwargs))
        if "pg_dump" in " ".join(arguments):
            kwargs["stdout_file"].write(b"PGDMPsynthetic")
        return ""

    monkeypatch.setattr(support, "run", fake_run)
    configuration = {
        "services": {
            "autojobs-api": {
                "environment": {
                    "AUTOJOBS_DATABASE_URL": "postgresql+psycopg://autojobs:fixture%23password@db:5432/autojobs"
                }
            }
        }
    }
    result = support.backup_database(
        tmp_path, configuration, {"postgres_container": "db"}
    )
    assert result["size"] > 5
    assert calls[0][1]["input_bytes"] == b"fixture#password\n"
    assert all("fixture#password" not in " ".join(command) for command, _ in calls)
    assert calls[1][0][-1] == support.RESTORE_LIST_SCRIPT
    assert "pg_restore --list" in calls[1][0][-1]
    assert 'exit "$restore_status"' in calls[1][0][-1]


def test_public_ready_waits_for_dns_propagation(monkeypatch):
    attempts = []

    def once(url, digest):
        attempts.append((url, digest))
        if len(attempts) == 1:
            raise support.UpgradeError("短暂旧IP")

    monkeypatch.setattr(support, "_public_ready_once", once)
    monkeypatch.setattr(support.time, "sleep", lambda seconds: None)
    support.public_ready("https://fixture.invalid/autojobs/", "digest")
    assert len(attempts) == 2


def test_public_ready_has_bounded_wait(monkeypatch):
    clock = iter([0, 46])
    monkeypatch.setattr(support.time, "monotonic", lambda: next(clock))

    def fail(*args):
        raise support.UpgradeError("仍未就绪")

    monkeypatch.setattr(support, "_public_ready_once", fail)
    with pytest.raises(support.UpgradeError, match="仍未就绪"):
        support.public_ready("https://fixture.invalid/autojobs/", "digest")


@pytest.mark.parametrize("moved_tag", [True, False])
def test_preflight_rejects_moved_old_tag_or_mixed_running_images(
    tmp_path, monkeypatch, moved_tag
):
    manifest = {"files": {name: {} for name in upgrade.REQUIRED}}
    configuration = {
        "services": {name: {"image": "original:tag"} for name in support.SERVICES}
    }
    existing = {name: {"Image": "sha256:old"} for name in support.SERVICES}
    if not moved_tag:
        existing["autojobs-control"]["Image"] = "sha256:other"
    monkeypatch.setattr(upgrade, "verify_payload", lambda *args: manifest)
    monkeypatch.setattr(
        upgrade, "read_state", lambda *args: {"settings": {"project_name": "test"}}
    )
    monkeypatch.setattr(upgrade, "layout", lambda *args: {})
    monkeypatch.setattr(upgrade, "containers", lambda *args: (configuration, existing))
    monkeypatch.setattr(upgrade, "reject_external_configuration", lambda *args: None)
    monkeypatch.setattr(upgrade, "inspect", lambda *args: {"Id": "sha256:moved"})
    monkeypatch.setattr(
        upgrade, "probe", lambda *args: pytest.fail("不得运行无法恢复的镜像")
    )
    with pytest.raises(support.UpgradeError):
        upgrade.check(tmp_path, tmp_path, None)


def test_input_kwargs_never_include_unused_stdin(monkeypatch):
    observed = []

    def execute(arguments, **kwargs):
        observed.append(kwargs)
        assert "stdin" not in kwargs
        return type("Response", (), {"returncode": 0, "stdout": b"fixture"})()

    monkeypatch.setattr(support.subprocess, "run", execute)
    assert support.run(["fixture"], input_bytes=b"request") == "fixture"
    assert observed[0]["input"] == b"request"


def test_conflicting_stdin_rejected_before_command(tmp_path, monkeypatch):
    monkeypatch.setattr(
        support.subprocess, "run", lambda *args, **kwargs: pytest.fail("不能启动")
    )
    with (
        (tmp_path / "input").open("wb+") as stream,
        pytest.raises(support.UpgradeError, match="同时"),
    ):
        support.run(["fixture"], input_bytes=b"request", stdin_file=stream)


@pytest.mark.parametrize("service", support.SERVICES)
def test_candidate_or_restore_wrong_image_never_starts(
    tmp_path, monkeypatch, container, service
):
    commands = []
    created = {
        name: {**copy.deepcopy(container), "Image": "sha256:verified"}
        for name in support.SERVICES
    }
    created[service]["Image"] = "sha256:unverified"
    monkeypatch.setattr(
        upgrade, "run", lambda command, **kwargs: commands.append(command)
    )
    monkeypatch.setattr(upgrade, "containers", lambda *args, **kwargs: ({}, created))
    with pytest.raises(support.UpgradeError, match="不可变ID"):
        upgrade.create_checked(
            ["fixture"],
            tmp_path,
            {},
            None,
            {name: "sha256:verified" for name in support.SERVICES},
            {name: container for name in support.SERVICES},
        )
    assert commands == [
        ["fixture", "create", "--no-build", "--pull", "never", *support.SERVICES]
    ]
    assert all("start" not in command for command in commands)


@pytest.mark.parametrize(
    "extra", [{"build": "."}, {"pull_policy": "always"}, {"depends_on": {"other": {}}}]
)
def test_build_pull_and_dependency_start_rejected(tmp_path, extra):
    (tmp_path / "compose.shared.yml").write_text("services: {}")
    configuration = {
        "services": {
            name: {"pull_policy": "never", **extra} for name in support.SERVICES
        }
    }
    with pytest.raises(support.UpgradeError, match="pull_policy"):
        support.reject_external_configuration(tmp_path, configuration)


@pytest.fixture
def resume_fixture(tmp_path, monkeypatch, container):
    (tmp_path / ".autojobs-upgrade").mkdir()
    (tmp_path / "manifest.json").write_text("{}")
    (tmp_path / "index.html").write_bytes(b"new frontend")
    (tmp_path / "upgrade_probe.py").write_text("fixture")
    settings = {
        "project_name": "fixture",
        "public_url": "https://fixture.invalid/autojobs/",
    }
    current = {
        name: {**copy.deepcopy(container), "Image": "sha256:verified"}
        for name in support.SERVICES
    }
    frozen = {
        "settings_sha256": "settings",
        "environment_sha256": "env",
        "tables": {"devices": "old-heartbeat"},
    }
    record = {
        "phase": "recovery_blocked",
        "bundle_sha256": support.sha(tmp_path / "manifest.json"),
        "installation_id": "fixture",
        "settings": settings,
        "protected": {},
        "guards": {},
        "frontend": str(tmp_path),
        "new_index_sha256": support.sha(tmp_path / "index.html"),
        "candidate_image_id": "sha256:verified",
        "candidate_override": str(tmp_path / "override"),
        "old_runtime": current,
        "frozen": frozen,
    }
    commands = []
    monkeypatch.setattr(
        upgrade,
        "verify_payload",
        lambda *args: {
            "files": {key: {} for key in upgrade.REQUIRED},
            "image": {"tag": "fixture:new"},
        },
    )
    monkeypatch.setattr(
        upgrade,
        "read_state",
        lambda *args: {"installation_id": "fixture", "settings": settings},
    )
    monkeypatch.setattr(upgrade, "image_identity", lambda *args: "sha256:verified")
    monkeypatch.setattr(upgrade, "containers", lambda *args, **kwargs: ({}, current))
    monkeypatch.setattr(
        upgrade, "run", lambda command, **kwargs: commands.append(command)
    )
    monkeypatch.setattr(upgrade, "wait_api", lambda *args: None)
    monkeypatch.setattr(upgrade, "public_ready", lambda *args: None)
    monkeypatch.setattr(upgrade, "identity", lambda *args: None)
    monkeypatch.setattr(
        upgrade,
        "probe",
        lambda *args, **kwargs: {**frozen, "tables": {"devices": "new-heartbeat"}},
    )
    monkeypatch.setattr(
        upgrade, "restore_program", lambda *args: pytest.fail("resume不能回退旧版")
    )
    return record, commands


def test_resume_keeps_new_heartbeat_and_original_backup_fingerprint(
    tmp_path, resume_fixture
):
    record, commands = resume_fixture
    upgrade.resume(tmp_path, tmp_path, record)
    assert record["phase"] == "complete"
    assert record["resumed_snapshot"]["tables"] == {"devices": "new-heartbeat"}
    assert record["frozen"]["tables"] == {"devices": "old-heartbeat"}
    assert any(command[-2:] == ["start", "autojobs-control"] for command in commands)
    assert not any("restore" in command for command in commands)


@pytest.mark.parametrize("invalid", ["bundle", "identity", "configuration", "image"])
def test_resume_invalid_preconditions_never_start(
    tmp_path, monkeypatch, resume_fixture, invalid
):
    record, commands = resume_fixture
    if invalid == "bundle":
        record["bundle_sha256"] = "wrong"
    elif invalid == "identity":
        record["installation_id"] = "wrong"
    elif invalid == "configuration":
        record["protected"] = {str(tmp_path / "index.html"): "wrong"}
    else:
        monkeypatch.setattr(upgrade, "image_identity", lambda *args: "sha256:wrong")
    with pytest.raises(support.UpgradeError):
        upgrade.resume(tmp_path, tmp_path, record)
    assert not commands


def test_resume_incompatible_database_keeps_control_stopped(
    tmp_path, monkeypatch, resume_fixture
):
    record, commands = resume_fixture

    def incompatible(*args, **kwargs):
        raise support.UpgradeError("只读兼容检查失败")

    monkeypatch.setattr(upgrade, "probe", incompatible)
    with pytest.raises(support.UpgradeError, match="重新resume"):
        upgrade.resume(tmp_path, tmp_path, record)
    assert record["phase"] == "recovery_blocked"
    assert not any("start" in command for command in commands)
    assert commands[-1][-2:] == ["stop", "autojobs-control"]


def test_old_host_tls_failure_rejected_before_apply_side_effects(tmp_path, monkeypatch):
    (tmp_path / "index.html").write_bytes(b"old frontend")
    settings = {
        "project_name": "fixture",
        "public_url": "https://fixture.invalid/autojobs/",
    }
    manifest = {"files": {name: {} for name in upgrade.REQUIRED}}
    configuration = {
        "services": {name: {"image": "original:tag"} for name in support.SERVICES}
    }
    existing = {name: {"Image": "sha256:old"} for name in support.SERVICES}
    monkeypatch.setattr(upgrade, "verify_payload", lambda *args: manifest)
    monkeypatch.setattr(upgrade, "read_state", lambda *args: {"settings": settings})
    monkeypatch.setattr(upgrade, "layout", lambda *args: {"frontend": tmp_path})
    monkeypatch.setattr(upgrade, "containers", lambda *args: (configuration, existing))
    monkeypatch.setattr(upgrade, "reject_external_configuration", lambda *args: None)
    monkeypatch.setattr(upgrade, "inspect", lambda *args: {"Id": "sha256:old"})
    monkeypatch.setattr(
        upgrade, "probe", lambda *args: pytest.fail("TLS失败后不继续数据库检查")
    )
    monkeypatch.setattr(
        upgrade,
        "run",
        lambda *args, **kwargs: pytest.fail("预检失败不能导入镜像或停止服务"),
    )

    def tls_failure(url, expected):
        assert url == settings["public_url"]
        assert expected == hashlib.sha256(b"old frontend").hexdigest()
        raise support.UpgradeError("公网HTTPS校验失败；未绕过证书校验。")

    monkeypatch.setattr(upgrade, "public_ready", tls_failure)
    with pytest.raises(support.UpgradeError, match="HTTPS"):
        upgrade.apply(tmp_path, tmp_path, None)


def test_probe_pins_image_and_keeps_never_policy_without_unsupported_flag(monkeypatch):
    image_id = "sha256:" + "a" * 64
    output = {key: {} for key in support.SNAPSHOT_KEYS}
    output["ok"] = True
    commands = []

    def execute(command, **kwargs):
        commands.append(command)
        if command[-3:] == ["config", "--format", "json"]:
            return json.dumps(
                {
                    "services": {
                        "autojobs-api": {"image": "fixture:tag", "pull_policy": "never"}
                    }
                }
            )
        assert (
            "--pull" not in command
            and "--no-deps" in command
            and "--build" not in command
        )
        override = Path(command[command.index("-f") + 1])
        assert json.loads(override.read_text("utf-8")) == {
            "services": {"autojobs-api": {"image": image_id, "pull_policy": "never"}}
        }
        assert kwargs["input_bytes"] == b"fixture source"
        return json.dumps(output)

    monkeypatch.setattr(support, "run", execute)
    monkeypatch.setattr(support, "inspect", lambda *args: {"Id": image_id})
    assert (
        support.probe(["fixture"], b"fixture source", expected_image=image_id) == output
    )
    assert len(commands) == 2


@pytest.mark.parametrize("policy", ["always", "build", None])
def test_probe_never_weakens_pull_policy(monkeypatch, policy):
    calls = []

    def execute(command, **kwargs):
        calls.append(command)
        return json.dumps(
            {
                "services": {
                    "autojobs-api": {"image": "fixture:tag", "pull_policy": policy}
                }
            }
        )

    monkeypatch.setattr(support, "run", execute)
    with pytest.raises(support.UpgradeError):
        support.probe(["fixture"], b"source", expected_image="sha256:" + "a" * 64)
    assert len(calls) == 1


def test_invalid_database_archive_never_returns_success(tmp_path, monkeypatch):
    calls = []

    def fake_run(arguments, **kwargs):
        calls.append(arguments)
        if "pg_dump" in " ".join(arguments):
            kwargs["stdout_file"].write(b"invalid archive fixture")
            return ""
        assert arguments[-1] == support.RESTORE_LIST_SCRIPT
        raise support.UpgradeError("升级命令执行失败（退出码 1）；原始响应已隐藏。")

    monkeypatch.setattr(support, "run", fake_run)
    configuration = {
        "services": {
            "autojobs-api": {
                "environment": {
                    "AUTOJOBS_DATABASE_URL": "postgresql+psycopg://autojobs:synthetic@db:5432/autojobs"
                }
            }
        }
    }
    with pytest.raises(support.UpgradeError, match="退出码 1"):
        support.backup_database(tmp_path, configuration, {"postgres_container": "db"})
    assert len(calls) == 2


def migration_snapshots():
    frozen = {key: {} for key in support.SNAPSHOT_KEYS}
    frozen.update(
        {
            "snapshot_version": 1,
            "identity": {
                "database": "autojobs",
                "user": "autojobs",
                "schema": "public",
                "comment": "autojobs-install:fixture",
            },
            "revision": [support.SOURCE_REVISION],
            "active_runs": 0,
            "tables": {
                "users": "existing-admin-and-member",
                "tasks": "existing-owned-tasks",
                "mcp_tokens": "existing-valid-and-revoked-tokens",
            },
            "settings_sha256": "original-settings",
            "environment_sha256": "original-environment",
        }
    )
    migrated = copy.deepcopy(frozen)
    migrated.update(
        {
            "revision": [support.TARGET_REVISION],
            "tables": {
                "users": "existing-admin-and-member",
                "tasks": "existing-owned-tasks",
                "mcp_tokens": "existing-valid-and-revoked-tokens",
                "api_tokens": "empty",
            },
            "legacy_snapshot": copy.deepcopy(frozen),
            "migration_initial": True,
        }
    )
    return frozen, migrated


def test_migration_identity_is_explicitly_stage_bound():
    frozen, migrated = migration_snapshots()
    support.identity(frozen, "fixture")
    support.identity(migrated, "fixture", support.TARGET_REVISION)
    with pytest.raises(support.UpgradeError):
        support.identity(migrated, "fixture")
    with pytest.raises(support.UpgradeError):
        support.identity(frozen, "fixture", support.TARGET_REVISION)


@pytest.mark.parametrize(
    "changed", ["missing_projection", "old_data", "new_data", "revision", "identity"]
)
def test_migration_verification_rejects_unapproved_changes(changed):
    frozen, migrated = migration_snapshots()
    record = {"installation_id": "fixture", "frozen": frozen}
    upgrade.verify_migrated(record, migrated)
    if changed == "missing_projection":
        migrated.pop("legacy_snapshot")
    elif changed == "old_data":
        migrated["legacy_snapshot"]["tables"]["tasks"] = "changed"
    elif changed == "new_data":
        migrated["migration_initial"] = False
    elif changed == "revision":
        migrated["revision"] = ["0003_mcp_tokens"]
    else:
        migrated["identity"]["comment"] = "other-installation"
    with pytest.raises(support.UpgradeError):
        upgrade.verify_migrated(record, migrated)


@pytest.mark.parametrize(
    "phase",
    [
        "migrating",
        "migrated",
        "verified",
        "opening_api",
        "api_open",
        "migration_blocked",
    ],
)
def test_migration_started_always_freezes_without_restoring_old_program(
    tmp_path, monkeypatch, phase
):
    (tmp_path / ".autojobs-upgrade").mkdir()
    record = {
        "phase": phase,
        "migration_started": True,
        "operation_id": "a" * 32,
        "candidate_image_id": "sha256:new",
        "candidate_override": str(tmp_path / "override"),
        "settings": {"project_name": "fixture"},
    }
    calls = []
    monkeypatch.setattr(
        upgrade, "stop_migration", lambda *args: calls.append("migration-stopped")
    )
    monkeypatch.setattr(upgrade, "stop", lambda *args: calls.append("services-stopped"))
    monkeypatch.setattr(
        upgrade, "old_command", lambda *args: pytest.fail("迁移后不能恢复旧程序")
    )
    with pytest.raises(support.UpgradeError, match="resume"):
        upgrade.restore_program(tmp_path, tmp_path, record)
    assert calls == ["migration-stopped", "services-stopped"]
    assert record["phase"] == "migration_blocked"


@pytest.mark.parametrize("fails", [False, True])
def test_migration_is_pinned_and_terminated_even_on_command_failure(monkeypatch, fails):
    stopped = []
    image_id, operation_id = "sha256:" + "a" * 64, "b" * 32
    frozen, _ = migration_snapshots()
    monkeypatch.setattr(support, "stop_migration", lambda *args: stopped.append(args))

    def execute(command, source, expected, **kwargs):
        assert command == ["fixture"] and expected == image_id
        assert source == b"verified probe source"
        assert kwargs["arguments"][0] == "--migrate"
        assert json.loads(kwargs["arguments"][1]) == {
            key: frozen[key]
            for key in ("identity", "settings_sha256", "environment_sha256")
        }
        assert kwargs["run_options"] == [
            "--name",
            "autojobs-migration-" + operation_id,
            "--label",
            "com.autojobs.upgrade.transaction=" + operation_id,
        ]
        if fails:
            raise support.UpgradeError("timeout")
        return ""

    monkeypatch.setattr(support, "image_python", execute)
    if fails:
        with pytest.raises(support.UpgradeError, match="timeout"):
            support.migrate(
                ["fixture"], image_id, operation_id, b"verified probe source", frozen
            )
    else:
        support.migrate(
            ["fixture"], image_id, operation_id, b"verified probe source", frozen
        )
    assert stopped == [(operation_id, image_id)] * 2


@pytest.mark.parametrize("invalid", ["image", "label", "operation", "multiple"])
def test_migration_cleanup_never_stops_an_unowned_container(monkeypatch, invalid):
    image_id, operation_id = "sha256:" + "a" * 64, "b" * 32
    commands = []
    current = {
        "Image": image_id,
        "Config": {"Labels": {"com.autojobs.upgrade.transaction": operation_id}},
    }
    if invalid == "image":
        current["Image"] = "sha256:other"
    if invalid == "label":
        current["Config"]["Labels"].clear()
    monkeypatch.setattr(
        support,
        "run",
        lambda command, **kwargs: (
            commands.append(command) or ("one two" if invalid == "multiple" else "one")
        ),
    )
    monkeypatch.setattr(support, "inspect", lambda *args: current)
    with pytest.raises(support.UpgradeError):
        support.stop_migration(
            "invalid" if invalid == "operation" else operation_id, image_id
        )
    assert not any("rm" in command for command in commands)


def test_completed_previous_state_must_validate_before_new_preflight(
    tmp_path, monkeypatch
):
    def invalid_status(*args):
        raise support.UpgradeError("previous-drift")

    monkeypatch.setattr(upgrade, "status", invalid_status)
    monkeypatch.setattr(
        upgrade, "verify_payload", lambda *args: pytest.fail("不能接管漂移的已完成升级")
    )
    with pytest.raises(support.UpgradeError, match="previous-drift"):
        upgrade.check(tmp_path, tmp_path, {"phase": "complete"})


@pytest.fixture
def migration_resume(tmp_path, monkeypatch, container):
    installed, bundle = tmp_path / "installed", tmp_path / "bundle"
    (installed / ".autojobs-upgrade").mkdir(parents=True)
    (bundle / "frontend").mkdir(parents=True)
    (bundle / "frontend/index.html").write_bytes(b"new homepage")
    (bundle / "upgrade_probe.py").write_text("fixture")
    (bundle / "manifest.json").write_text("{}")
    (installed / "index.html").write_bytes(b"old homepage")
    frozen, migrated = migration_snapshots()
    settings = {
        "project_name": "fixture",
        "public_url": "https://fixture.invalid/autojobs/",
    }
    image_id = "sha256:" + "a" * 64
    runtime = {
        service: {**copy.deepcopy(container), "Image": image_id}
        for service in support.SERVICES
    }
    record = {
        "phase": "migration_blocked",
        "migration_started": True,
        "operation_id": "b" * 32,
        "source_revision": support.SOURCE_REVISION,
        "target_revision": support.TARGET_REVISION,
        "installation_id": "fixture",
        "settings": settings,
        "protected": {},
        "proxy": {},
        "files": {},
        "bundle_sha256": support.sha(bundle / "manifest.json"),
        "candidate_image_id": image_id,
        "candidate_override": str(tmp_path / "override"),
        "old_runtime": runtime,
        "frontend": str(installed),
        "old_index_sha256": support.sha(installed / "index.html"),
        "new_index_sha256": support.sha(bundle / "frontend/index.html"),
        "index_mode": 0o644,
        "frozen": frozen,
    }
    for filename in ("install.sh", "install-container.sh"):
        launcher = installed / filename
        launcher.write_text("old launcher")
        record["files"][str(launcher)] = {
            "sha256": support.sha(launcher),
            "mode": 0o644,
        }
    commands = []
    manifest = {
        "files": {name: {} for name in upgrade.REQUIRED},
        "image": {"tag": "fixture:new"},
    }
    monkeypatch.setattr(upgrade, "verify_payload", lambda *args: manifest)
    monkeypatch.setattr(
        upgrade,
        "read_state",
        lambda *args: {"installation_id": "fixture", "settings": settings},
    )
    monkeypatch.setattr(upgrade, "image_identity", lambda *args: image_id)
    monkeypatch.setattr(
        upgrade, "stop_migration", lambda *args: commands.append("stop-migration")
    )
    monkeypatch.setattr(upgrade, "stop", lambda *args: commands.append("stop-services"))
    monkeypatch.setattr(upgrade, "migrate", lambda *args: commands.append("migrate"))
    monkeypatch.setattr(
        upgrade, "create_checked", lambda *args: commands.append("create")
    )
    monkeypatch.setattr(upgrade, "apply_proxy", lambda *args: commands.append("proxy"))
    monkeypatch.setattr(upgrade, "verify_proxy", lambda *args: None)
    monkeypatch.setattr(
        upgrade,
        "verify_resume_runtime",
        lambda *args: commands.append("runtime-checked"),
    )
    monkeypatch.setattr(
        upgrade, "probe", lambda *args, **kwargs: copy.deepcopy(migrated)
    )
    monkeypatch.setattr(
        upgrade, "run", lambda command, **kwargs: commands.append(command[-2:])
    )
    monkeypatch.setattr(upgrade, "wait_api", lambda *args: None)
    monkeypatch.setattr(upgrade, "public_ready", lambda *args: None)
    monkeypatch.setattr(upgrade, "containers", lambda *args: ({}, runtime))
    return installed, bundle, record, migrated, commands


@pytest.mark.parametrize("revision", [support.SOURCE_REVISION, support.TARGET_REVISION])
def test_migration_resume_continues_known_revision_without_replacing_frozen_evidence(
    monkeypatch, migration_resume, revision
):
    installed, bundle, record, migrated, commands = migration_resume
    original = copy.deepcopy(record["frozen"])
    current = copy.deepcopy(
        original if revision == support.SOURCE_REVISION else migrated
    )
    current["revision"] = [revision]
    monkeypatch.setattr(
        upgrade,
        "probe",
        lambda *args, **kwargs: copy.deepcopy(
            migrated if kwargs.get("validate") else current
        ),
    )
    upgrade.resume(installed, bundle, record)
    assert record["phase"] == "complete" and record["frozen"] == original
    assert commands.count("migrate") == (revision != support.TARGET_REVISION)
    assert (
        commands.index("create")
        < commands.index(["start", "autojobs-api"])
        < commands.index(["start", "autojobs-control"])
    )
    upgrade.verify_guards(record)
    assert (installed / "index.html").read_bytes() == b"new homepage"


@pytest.mark.parametrize("changed", ["legacy", "initial", "revision"])
def test_unopened_migration_resume_rejects_database_drift(migration_resume, changed):
    installed, bundle, record, migrated, commands = migration_resume
    if changed == "legacy":
        migrated["legacy_snapshot"]["tables"]["tasks"] = "external-write"
    elif changed == "initial":
        migrated["migration_initial"] = False
    else:
        migrated["revision"] = ["unexpected"]
    with pytest.raises(support.UpgradeError, match="保持冻结"):
        upgrade.resume(installed, bundle, record)
    assert record["phase"] == "migration_blocked"
    assert "create" not in commands and "migrate" not in commands
    assert not any(
        isinstance(command, list) and command[0] == "start" for command in commands
    )


def test_opened_migration_resume_preserves_new_data_and_does_not_remigrate(
    migration_resume,
):
    installed, bundle, record, migrated, commands = migration_resume
    record["api_was_opened"] = True
    migrated["migration_initial"] = False
    migrated["legacy_snapshot"]["tables"]["users"] = "new-business-write"
    upgrade.resume(installed, bundle, record)
    assert record["phase"] == "complete" and "migrate" not in commands
    assert (
        record["resumed_snapshot"]["legacy_snapshot"]["tables"]["users"]
        == "new-business-write"
    )
    assert record["frozen"]["tables"]["users"] == "existing-admin-and-member"


@pytest.fixture
def resumed_containers(tmp_path, monkeypatch, container):
    old_image, candidate_image = "sha256:old", "sha256:new"
    old_override, candidate_override = (
        tmp_path / "previous.json",
        tmp_path / "candidate.json",
    )
    originals = {}
    for service in support.SERVICES:
        original = copy.deepcopy(container)
        original["Image"] = old_image
        original["Config"]["Labels"]["com.docker.compose.service"] = service
        original["Config"]["Labels"]["com.docker.compose.project.config_files"] = (
            ",".join(upgrade.expected_files(tmp_path, old_override))
        )
        originals[service] = original
    actual = copy.deepcopy(originals)
    configuration = {
        "services": {
            service: {**definition(), "image": candidate_image}
            for service in support.SERVICES
        }
    }
    calls = []

    def run(command, **kwargs):
        calls.append(command)
        return (
            json.dumps(configuration)
            if command[-3:] == ["config", "--format", "json"]
            else command[-1]
        )

    monkeypatch.setattr(upgrade, "run", run)
    monkeypatch.setattr(upgrade, "inspect", lambda identifier: actual[identifier])
    record = {
        "settings": {"project_name": "fixture"},
        "old_runtime": originals,
        "old_images": {service: old_image for service in support.SERVICES},
        "candidate_image_id": candidate_image,
        "old_override": str(old_override),
        "candidate_override": str(candidate_override),
    }
    return record, actual, calls


@pytest.mark.parametrize(
    "candidate_services", [[], ["autojobs-api"], list(support.SERVICES)]
)
def test_resume_accepts_original_candidate_and_interrupted_mixed_containers(
    tmp_path, resumed_containers, candidate_services
):
    record, actual, calls = resumed_containers
    for service in candidate_services:
        actual[service]["Image"] = record["candidate_image_id"]
        actual[service]["Config"]["Image"] = record["candidate_image_id"]
        actual[service]["Config"]["Labels"][
            "com.docker.compose.project.config_files"
        ] = ",".join(
            upgrade.expected_files(tmp_path, Path(record["candidate_override"]))
        )
    upgrade.verify_resume_runtime(tmp_path, record, ["fixture"])
    assert len(calls) == 3
    assert not any("stop" in call or "create" in call for call in calls)


@pytest.mark.parametrize(
    "drift", ["resources", "environment", "project", "image", "command"]
)
def test_resume_rejects_runtime_drift_before_mutating_containers(
    tmp_path, resumed_containers, drift
):
    record, actual, calls = resumed_containers
    current = actual["autojobs-api"]
    if drift == "resources":
        current["HostConfig"]["Memory"] *= 2
    elif drift == "environment":
        current["Config"]["Env"].append("AUTOJOBS_UNTRACKED=changed")
    elif drift == "project":
        current["Config"]["Labels"]["com.docker.compose.project"] = "unrelated"
    elif drift == "image":
        current["Image"] = "sha256:unrelated"
    else:
        current["Config"]["Cmd"] = ["other-program"]
    with pytest.raises(support.UpgradeError):
        upgrade.verify_resume_runtime(tmp_path, record, ["fixture"])
    assert not any("stop" in call or "create" in call for call in calls)


@pytest.mark.parametrize("revision", [support.SOURCE_REVISION, support.TARGET_REVISION])
def test_supported_source_accepts_only_explicit_known_schema(revision):
    frozen, migrated = migration_snapshots()
    value = frozen if revision == support.SOURCE_REVISION else migrated
    assert upgrade.supported_source(value, "fixture") == revision


@pytest.mark.parametrize(
    "revision",
    [
        [],
        ["0002_platform"],
        ["0003_mcp_tokens"],
        ["unknown"],
        [support.SOURCE_REVISION, support.TARGET_REVISION],
    ],
)
def test_supported_source_rejects_ambiguous_or_partial_schema(revision):
    with pytest.raises(support.UpgradeError, match="支持"):
        upgrade.supported_source({"revision": revision}, "fixture")


@pytest.mark.parametrize("table", ["users", "tasks", "mcp_tokens"])
def test_v21_migration_keeps_existing_ownership_and_mcp_records(table):
    frozen, migrated = migration_snapshots()
    record = {"installation_id": "fixture", "frozen": frozen}
    upgrade.verify_migrated(record, migrated)
    migrated["legacy_snapshot"]["tables"][table] = "unapproved-write"
    with pytest.raises(support.UpgradeError, match="摘要"):
        upgrade.verify_migrated(record, migrated)


def test_v21_resume_rejects_obsolete_intermediate_revision(
    migration_resume, monkeypatch
):
    installed, bundle, record, migrated, commands = migration_resume
    migrated["revision"] = ["0003_mcp_tokens"]
    monkeypatch.setattr(
        upgrade, "probe", lambda *args, **kwargs: copy.deepcopy(migrated)
    )
    with pytest.raises(support.UpgradeError, match="保持冻结"):
        upgrade.resume(installed, bundle, record)
    assert record["phase"] == "migration_blocked"
    assert "migrate" not in commands and "create" not in commands


def test_proxy_state_carries_completed_digest_without_rewriting_installation(tmp_path):
    state = {
        "nginx": {
            "snippet": str(tmp_path / "snippet"),
            "site": str(tmp_path / "site"),
            "snippet_sha256": "initial",
        }
    }
    previous = {
        "phase": "complete",
        "proxy": {
            "snippet": state["nginx"]["snippet"],
            "site": state["nginx"]["site"],
            "after_sha256": "v2-digest",
        },
    }
    updated = upgrade.proxy_state(state, previous)
    assert updated["nginx"]["snippet_sha256"] == "v2-digest"
    assert state["nginx"]["snippet_sha256"] == "initial"
    previous["proxy"]["site"] = "other-site"
    with pytest.raises(support.UpgradeError, match="归属"):
        upgrade.proxy_state(state, previous)


def test_proxy_state_recovered_retry_uses_verified_original_digest(tmp_path):
    snippet, site, index = (
        tmp_path / "snippet",
        tmp_path / "site",
        tmp_path / "index.html",
    )
    snippet.write_bytes(b"v2-proxy")
    site.write_bytes(b"shared-site")
    index.write_bytes(b"v2-index")
    state = {
        "nginx": {
            "snippet": str(snippet),
            "site": str(site),
            "snippet_sha256": "initial",
        }
    }
    previous = {
        "phase": "recovered",
        "protected": {str(site): support.sha(site), str(snippet): support.sha(snippet)},
        "frontend": str(tmp_path),
        "old_index_sha256": support.sha(index),
        "proxy": {
            "snippet": str(snippet),
            "site": str(site),
            "before_sha256": support.sha(snippet),
        },
    }
    assert upgrade.proxy_state(state, previous)["nginx"][
        "snippet_sha256"
    ] == support.sha(snippet)
    snippet.write_bytes(b"unexpected")
    with pytest.raises(support.UpgradeError):
        upgrade.proxy_state(state, previous)


def test_patch_resume_keeps_member_token_data_and_target_schema(
    tmp_path, monkeypatch, resume_fixture
):
    record, _commands = resume_fixture
    record["source_revision"] = support.TARGET_REVISION
    record["target_revision"] = support.TARGET_REVISION
    calls = []
    monkeypatch.setattr(
        upgrade,
        "identity",
        lambda snapshot, installation, revision: calls.append(revision),
    )
    upgrade.resume(tmp_path, tmp_path, record)
    assert calls == [support.TARGET_REVISION] and record["phase"] == "complete"
    assert record["resumed_snapshot"]["tables"]["devices"] == "new-heartbeat"


@pytest.mark.parametrize("changed", [False, True])
def test_patch_apply_never_migrates_and_requires_whole_snapshot(
    migration_resume, monkeypatch, changed
):
    installed, bundle, prior, snapshot, commands = migration_resume
    snapshot["migration_initial"] = False
    snapshot["tables"]["mcp_tokens"] = {
        "count": 3,
        "sha256": "personal-and-platform-tokens",
    }
    snapshot["tables"]["users"] = {"count": 4, "sha256": "admin-member-accounts"}
    runtime = prior["old_runtime"]
    image_id = prior["candidate_image_id"]
    old_configuration = {
        "services": {service: {"image": "old-version"} for service in support.SERVICES}
    }
    new_configuration = copy.deepcopy(old_configuration)
    for service in support.SERVICES:
        new_configuration["services"][service]["image"] = image_id
    manifest = {
        "image": {"tag": "new-version"},
        "files": {
            "frontend/index.html": {
                "sha256": support.sha(bundle / "frontend/index.html")
            }
        },
    }
    state = {"installation_id": "fixture", "settings": prior["settings"]}
    monkeypatch.setattr(
        upgrade,
        "check",
        lambda *args: (
            manifest,
            state,
            {"frontend": installed},
            ["old"],
            old_configuration,
            runtime,
        ),
    )
    monkeypatch.setattr(upgrade, "protected_files", lambda *args: {})
    monkeypatch.setattr(upgrade, "backup_files", lambda *args: prior["files"])
    monkeypatch.setattr(upgrade, "plan_proxy", lambda *args: {})
    monkeypatch.setattr(upgrade, "prepare_proxy", lambda *args: {})
    monkeypatch.setattr(upgrade, "prepare_assets", lambda *args: None)
    monkeypatch.setattr(upgrade, "backup_database", lambda *args: {})
    monkeypatch.setattr(upgrade, "inspect", lambda *args: {"Id": image_id})

    def process(command, **kwargs):
        if command[-3:] == ["config", "--format", "json"]:
            return json.dumps(new_configuration)
        return "image-present"

    monkeypatch.setattr(upgrade, "run", process)
    counter = []

    def checked(*args, **kwargs):
        value = copy.deepcopy(snapshot)
        counter.append(kwargs.get("validate", False))
        if changed and kwargs.get("validate"):
            value["tables"]["mcp_tokens"] = "unexpected-write"
        return value

    monkeypatch.setattr(upgrade, "probe", checked)
    monkeypatch.setattr(
        upgrade, "migrate", lambda *args: pytest.fail("patch must not execute DDL")
    )
    monkeypatch.setattr(
        upgrade, "restore_program", lambda *args: commands.append("restored")
    )
    if changed:
        with pytest.raises(support.UpgradeError, match="恢复原程序"):
            upgrade.apply(installed, bundle, None)
        assert "create" not in commands and "restored" in commands
    else:
        upgrade.apply(installed, bundle, None)
        journal = json.loads(upgrade.journal_path(installed).read_text())
        assert journal["phase"] == "complete" and "migration_started" not in journal
        assert journal["source_revision"] == support.TARGET_REVISION
        assert journal["frozen"]["tables"] == snapshot["tables"]
        assert "create" in commands
