"""批准站点与升级编排联动；真实文件摘要，Docker/数据库边界由独占演练覆盖。"""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
# 从唯一交付目录加载入口，复用相同的真实文件夹具。
sys.path.insert(0, str(ROOT / "config/deploy"))
import upgrade_server as upgrade
import upgrade_site as site
from test_upgrade_site import build, fixture, persist
from upgrade_support import SERVICES, TARGET_REVISION, UpgradeError

__all__ = ["fixture"]


@pytest.fixture
def preflight(fixture, monkeypatch):
    installed, bundle, state, previous, path, _journal, _ = fixture
    (installed / "compose.shared.yml").write_text("services: {}", encoding="utf-8")
    (bundle / "upgrade_probe.py").write_bytes(b"# synthetic probe transport boundary\n")
    configuration = {"services": {name: {"image": "old-tag", "pull_policy": "never"} for name in SERVICES}}
    runtime = {name: {"Image": previous["candidate_image_id"]} for name in SERVICES}
    snapshot = {"identity": {"database": "autojobs", "user": "autojobs", "schema": "public",
                             "comment": "autojobs-install:" + state["installation_id"]},
                "revision": [TARGET_REVISION], "active_runs": 0}
    seen = []

    def status(directory, record):
        seen.append(copy.deepcopy(record))
        upgrade.unchanged_configuration(record, changing_proxy=True)
        upgrade.verify_proxy(record["proxy"])

    def proxy(candidate_state, paths, candidate_bundle):
        assert candidate_state["nginx"]["after_sha256"] == site.sha(path)
        return {"before_sha256": "a" * 64, "after_sha256": "a" * 64}

    monkeypatch.setattr(upgrade, "status", status)
    monkeypatch.setattr(upgrade, "verify_payload", lambda bundle: {"files": dict.fromkeys(upgrade.REQUIRED)})
    monkeypatch.setattr(upgrade, "read_state", lambda installed: state)
    monkeypatch.setattr(upgrade, "layout", lambda state: {"site": path, "snippet": Path(state["nginx"]["snippet"]), "frontend": Path(previous["frontend"])})
    monkeypatch.setattr(upgrade, "compose", lambda *args: ["fixture-compose"])
    monkeypatch.setattr(upgrade, "containers", lambda *args: (configuration, runtime))
    monkeypatch.setattr(upgrade, "inspect", lambda image: {"Id": previous["candidate_image_id"]})
    monkeypatch.setattr(upgrade, "public_ready", lambda *args: None)
    monkeypatch.setattr(upgrade, "probe", lambda *args, **kwargs: snapshot)
    monkeypatch.setattr(upgrade, "plan_proxy", proxy)
    return fixture, snapshot, seen


def test_default_rejects_drift_before_candidate_preflight(preflight):
    case, _, _ = preflight
    installed, bundle, _, previous, *_ = case
    with pytest.raises(UpgradeError, match="原配置"):
        upgrade.check(installed, bundle, previous)


def test_explicit_context_keeps_original_history_and_initial_state(preflight):
    case, _, seen = preflight
    installed, bundle, state, previous, _, journal, _ = case
    before = journal.read_bytes()
    original = copy.deepcopy(previous), copy.deepcopy(state)
    context = build(case)
    upgrade.check(installed, bundle, previous, site_context=context)
    assert (previous, state) == original and journal.read_bytes() == before
    assert seen[0]["protected"][str(case[4])] == context["accepted_site_sha256"]
    assert seen[0]["proxy"]["site_sha256"] == context["accepted_site_sha256"]


@pytest.mark.parametrize("condition", ["migration", "snippet", "active"])
def test_approval_does_not_expand_migration_proxy_or_active_run_scope(preflight, monkeypatch, condition):
    case, snapshot, _ = preflight
    installed, bundle, _, previous, *_ = case
    context = build(case)
    if condition == "migration":
        snapshot["revision"] = [upgrade.SOURCE_REVISION]
    elif condition == "active":
        snapshot["active_runs"] = 1
    else:
        monkeypatch.setattr(upgrade, "plan_proxy", lambda *args: {"before_sha256": "a" * 64, "after_sha256": "b" * 64})
    with pytest.raises(UpgradeError):
        upgrade.check(installed, bundle, previous, site_context=context)


def test_graph_change_after_probe_still_refuses_before_apply(preflight, monkeypatch):
    case, snapshot, _ = preflight
    installed, bundle, _, previous, _, journal, _ = case
    context = build(case)
    before = journal.read_bytes()

    def probe(*args, **kwargs):
        monkeypatch.setattr(site, "_nginx_dump", lambda *args: "other project changed during preflight")
        return snapshot

    monkeypatch.setattr(upgrade, "probe", probe)
    with pytest.raises(UpgradeError, match="配置图"):
        upgrade.check(installed, bundle, previous, site_context=context)
    assert journal.read_bytes() == before


def recovered(case):
    context, reference, _, previous = persist(case)
    record = site.accepted_previous(previous, context)
    record.update(phase="recovered", site_acceptance=reference,
                  bundle_sha256=site.sha(case[1] / "manifest.json"), old_override=None,
                  old_index_sha256=previous["new_index_sha256"])
    case[5].write_text(json.dumps(record), encoding="utf-8")
    return record


def test_recovered_same_package_carries_approval_without_new_flag(preflight):
    case, _, _ = preflight
    previous = recovered(case)
    upgrade.check(case[0], case[1], previous)


def test_recovered_approval_cannot_move_to_unapproved_package(preflight):
    case, _, _ = preflight
    previous = recovered(case)
    (case[1] / "manifest.json").write_bytes(b"different candidate")
    with pytest.raises(UpgradeError, match="同一修复包"):
        upgrade.check(case[0], case[1], previous)


@pytest.mark.parametrize("phase", ["backed_up", "opening_api", "starting_control", "complete", "recovered"])
def test_graph_guard_is_transactional_not_a_permanent_other_project_lock(fixture, monkeypatch, phase):
    context, reference, _, previous = persist(fixture)
    record = site.accepted_previous(previous, context)
    record.update(phase=phase, site_acceptance=reference)
    monkeypatch.setattr(site, "_nginx_dump", lambda *args: "later include graph")
    if phase in ("complete", "recovered"):
        upgrade.unchanged_configuration(record, changing_proxy=True)
    else:
        with pytest.raises(UpgradeError, match="配置图"):
            upgrade.unchanged_configuration(record, changing_proxy=True)


def test_apply_saves_exact_original_journal_and_new_approval_without_touching_shared_site(preflight, monkeypatch):
    case, snapshot, _ = preflight
    installed, bundle, state, previous, path, journal, _ = case
    raw_history = json.dumps(previous, separators=(",", ":")).encode() + b"\n\n"
    journal.write_bytes(raw_history)
    site_before = path.read_bytes()
    snippet = Path(previous["proxy"]["snippet"])
    snippet_before = snippet.read_bytes()
    (installed / "manifest.json").write_bytes(b"synthetic installation")
    (installed / ".autojobs-install").mkdir()
    (installed / ".autojobs-install/state.json").write_text(json.dumps(state), encoding="utf-8")
    for name in ("install.sh", "install-container.sh"):
        (installed / name).write_bytes(b"synthetic old launcher")
    (bundle / "frontend").mkdir()
    (bundle / "frontend/index.html").write_bytes(b"synthetic new index")
    context = build(case)
    new_image = "sha256:" + "c" * 64
    configuration = {"services": {name: {"image": "old-tag", "pull_policy": "never"} for name in SERVICES}}
    manifest = {"files": {"frontend/index.html": {"sha256": site.sha(bundle / "frontend/index.html")}},
                "image": {"tag": "new-tag"}}
    old_runtime = {name: {"Image": previous["candidate_image_id"]} for name in SERVICES}
    stage = {"created": False}
    commands = []
    monkeypatch.setattr(upgrade, "verify_payload", lambda *args: {**manifest, "files": {**manifest["files"], **dict.fromkeys(upgrade.REQUIRED)}})
    monkeypatch.setattr(upgrade, "private_path", site.private_path)
    monkeypatch.setattr(upgrade, "image_identity", lambda *args: new_image)
    monkeypatch.setattr(upgrade, "inspect", lambda image: {"Id": new_image if image == "new-tag" else previous["candidate_image_id"]})
    monkeypatch.setattr(upgrade, "containers", lambda *args: (configuration, {name: {"Image": new_image} for name in SERVICES} if stage["created"] else old_runtime))
    monkeypatch.setattr(upgrade, "plan_proxy", lambda *args: {
        "snippet": str(snippet), "site": str(path), "nginx_container": "fixture",
        "before_sha256": site.sha(snippet), "after_sha256": site.sha(snippet),
        "site_sha256": site.sha(path), "mode": 0o644, "candidate_text": snippet.read_text("utf-8")})

    def process(command, **kwargs):
        commands.append(command)
        if command[-3:] == ["config", "--format", "json"]:
            result = copy.deepcopy(configuration)
            for name in SERVICES:
                result["services"][name]["image"] = new_image
            return json.dumps(result)
        return "image-present"

    monkeypatch.setattr(upgrade, "run", process)
    monkeypatch.setattr(upgrade, "backup_database", lambda *args: {"synthetic": True})
    monkeypatch.setattr(upgrade, "prepare_assets", lambda *args: None)
    monkeypatch.setattr(upgrade, "stop", lambda *args: commands.append(["stop-old"]))
    monkeypatch.setattr(upgrade, "create_checked", lambda *args: stage.update(created=True))
    monkeypatch.setattr(upgrade, "probe", lambda *args, **kwargs: copy.deepcopy(snapshot))
    monkeypatch.setattr(upgrade, "migrate", lambda *args: pytest.fail("同schema不能执行DDL"))
    monkeypatch.setattr(upgrade, "wait_api", lambda *args: None)
    monkeypatch.setattr(upgrade, "prepare_proxy", upgrade.prepare_proxy)
    # 同片段路径调用真实apply_proxy，任何reload都会走真实外部边界并使本测试失败。
    upgrade.apply(installed, bundle, previous, site_context=context)
    completed = json.loads(journal.read_text("utf-8"))
    assert completed["phase"] == "complete" and not completed.get("migration_started")
    assert Path(completed["previous_journal"]).read_bytes() == raw_history
    assert completed["protected"][str(path)] == site.sha(path)
    site.verify_site_context(completed["site_acceptance"], check_current=False)
    assert path.read_bytes() == site_before and snippet.read_bytes() == snippet_before
    assert (Path(previous["frontend"]) / "index.html").read_bytes() == b"synthetic new index"
    assert ["stop-old"] in commands and any(command[-2:] == ["start", "autojobs-control"] for command in commands)
