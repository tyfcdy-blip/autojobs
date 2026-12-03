"""真实文件/摘要/回执验证；隔离Docker及Windows不具备的POSIX mode边界。

完整同组测试另在Linux容器执行，真实核验600/700，不将Windows权限适配当作Linux证据。
"""

from __future__ import annotations

import ast
import copy
import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "config/deploy"))
import upgrade_site as site
from upgrade_support import UpgradeError


def write(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(content)
    path.chmod(0o600)
    return str(path)


def sha(content):
    return hashlib.sha256(content).hexdigest()


@pytest.fixture
def fixture(tmp_path, monkeypatch):
    if os.name == "nt":
        from install_container import plain_path
        monkeypatch.setattr(site, "private_path", lambda path, directory=False: plain_path(str(path), directory=directory))
    installed, bundle = tmp_path / "installed", tmp_path / "bundle"
    installed.mkdir()
    bundle.mkdir()
    old = b"old site synthetic never print"
    current = b"current site synthetic secret never print"
    path = Path(write(tmp_path / "shared.conf", current))
    snippet = write(tmp_path / "autojobs.inc", b"snippet")
    override = write(installed / "override.json", b"override")
    env = write(installed / ".env.shared", b"secret=synthetic-secret")
    old_bundle = tmp_path / "old"
    old_manifest = write(old_bundle / "manifest.json", b"old manifest")
    write(bundle / "manifest.json", b"new manifest")
    index = write(installed / "frontend/index.html", b"old index")
    backup = write(installed / "history/site.backup", old)
    old_env = write(installed / "history/env.backup", b"secret=synthetic-secret")
    before = write(installed / "history/snippet.before", b"snippet-before")
    candidate = write(installed / "history/snippet.candidate", b"snippet")
    record = {
        "phase": "complete", "installation_id": "a" * 32, "installed_dir": str(installed),
        "protected": {str(path): sha(old), env: sha(Path(env).read_bytes())},
        "proxy": {"site": str(path), "site_sha256": sha(old), "snippet": snippet,
                  "after_sha256": sha(b"snippet"), "before_sha256": sha(b"snippet-before"),
                  "backup": before, "candidate": candidate},
        "files": {str(path): {"backup": backup, "sha256": sha(old)},
                  env: {"backup": old_env, "sha256": sha(Path(env).read_bytes())}},
        "guards": {}, "candidate_override": override, "candidate_override_sha256": sha(b"override"),
        "frontend": str(Path(index).parent), "new_index_sha256": sha(b"old index"),
        "bundle_dir": str(old_bundle), "bundle_sha256": sha(Path(old_manifest).read_bytes()),
        "candidate_image_id": "sha256:" + "b" * 64,
        "settings": {"nginx_container": "nginx"},
    }
    journal = Path(write(installed / ".autojobs-upgrade/current.json", json.dumps(record).encode()))
    state = {"installation_id": "a" * 32,
             "settings": {"public_url": "https://fixture.invalid/autojobs/"},
             "nginx": {"site": str(path), "snippet": snippet, "container_site": "/etc/nginx/site.conf"}}
    monkeypatch.setattr(site, "verify_payload", lambda bundle: {})
    monkeypatch.setattr(site, "_nginx_dump", lambda name: "synthetic full config graph")
    graph = []
    monkeypatch.setattr(site, "_validate_graph", lambda *args: graph.append(args))
    return installed, bundle, state, record, path, journal, graph


def build(fixture):
    installed, bundle, state, previous, path, *_ = fixture
    return site.build_site_context(installed, bundle, state, previous, site.sha(path))


def persist(fixture):
    context = build(fixture)
    installed, _, _, previous, path, journal, _ = fixture
    transaction = installed / "transaction"
    transaction.mkdir(mode=0o700)
    old_journal = Path(write(transaction / "previous.json", journal.read_bytes()))
    backup = write(transaction / "site.backup", path.read_bytes())
    reference = site.store_site_context(context, transaction,
                                       {str(path): {"backup": backup, "sha256": site.sha(path)}}, old_journal)
    return context, reference, transaction, previous


def test_python36_syntax():
    ast.parse((ROOT / "config/deploy/upgrade_site.py").read_text("utf-8"), feature_version=(3, 6))


def test_explicit_context_keeps_original_history_and_domain(fixture):
    previous, journal = copy.deepcopy(fixture[3]), fixture[5].read_bytes()
    context = build(fixture)
    effective = site.accepted_previous(fixture[3], context)
    assert fixture[3] == previous and fixture[5].read_bytes() == journal
    assert effective["protected"][str(fixture[4])] == site.sha(fixture[4])
    assert effective["proxy"]["site_sha256"] == site.sha(fixture[4])
    expected = copy.deepcopy(previous)
    expected["protected"][str(fixture[4])] = site.sha(fixture[4])
    expected["proxy"]["site_sha256"] = site.sha(fixture[4])
    assert effective == expected
    assert fixture[6][0][-1] == "fixture.invalid"


@pytest.mark.parametrize("phase", ["complete", "recovered"])
def test_no_drift_returns_none_for_repeat(fixture, phase):
    fixture[3]["phase"] = phase
    fixture[3]["protected"][str(fixture[4])] = site.sha(fixture[4])
    fixture[5].write_text(json.dumps(fixture[3]), encoding="utf-8")
    assert build(fixture) is None


@pytest.mark.parametrize("phase", ["backed_up", "freezing", "migration_blocked", "recovery_blocked", "recovered"])
def test_incomplete_or_recovered_new_drift_rejected(fixture, phase):
    fixture[3]["phase"] = phase
    fixture[5].write_text(json.dumps(fixture[3]), encoding="utf-8")
    with pytest.raises(UpgradeError):
        build(fixture)


@pytest.mark.parametrize("digest", ["", "x" * 64, "A" * 64, "0" * 64])
def test_wrong_pin_rejected(fixture, digest):
    with pytest.raises(UpgradeError):
        site.build_site_context(fixture[0], fixture[1], fixture[2], fixture[3], digest)


@pytest.mark.parametrize("target", ["environment", "backup", "manifest", "homepage", "snippet", "override", "journal"])
def test_associated_material_changes_refused(fixture, target):
    installed, _, _, previous, _, journal, _ = fixture
    paths = {"environment": installed / ".env.shared", "backup": installed / "history/env.backup",
             "manifest": Path(previous["bundle_dir"]) / "manifest.json",
             "homepage": installed / "frontend/index.html", "snippet": Path(previous["proxy"]["snippet"]),
             "override": Path(previous["candidate_override"]), "journal": journal}
    paths[target].write_bytes(b"changed-private-secret")
    with pytest.raises(UpgradeError) as error:
        build(fixture)
    assert "changed-private-secret" not in str(error.value)


def test_receipt_binds_private_backup_and_exact_previous_bytes(fixture):
    context, reference, transaction, _ = persist(fixture)
    receipt = json.loads(Path(reference["path"]).read_text("utf-8"))
    assert receipt["previous_journal_path"] == str(transaction / "previous.json")
    assert receipt["site_backup"] == str(transaction / "site.backup")
    assert receipt["previous_journal_sha256"] == context["previous_journal_sha256"]
    if os.name != "nt":
        assert Path(reference["path"]).stat().st_mode & 0o077 == 0
    fixture[5].write_bytes(b"new current journal legitimate")
    site.verify_site_context(reference)


@pytest.mark.parametrize("target", ["receipt", "previous", "backup", "candidate"])
def test_immutable_receipt_material_tamper_refused_even_complete(fixture, target):
    _, reference, transaction, _ = persist(fixture)
    paths = {"receipt": Path(reference["path"]), "previous": transaction / "previous.json",
             "backup": transaction / "site.backup", "candidate": fixture[1] / "manifest.json"}
    paths[target].write_bytes(b"tampered")
    with pytest.raises(UpgradeError):
        site.verify_site_context(reference, check_current=False)


def test_inflight_site_and_include_graph_drift_refused_but_complete_allows_new_graph(fixture, monkeypatch):
    _, reference, _, _ = persist(fixture)
    monkeypatch.setattr(site, "_nginx_dump", lambda name: "changed other project include")
    with pytest.raises(UpgradeError):
        site.verify_site_context(reference)
    site.verify_site_context(reference, check_current=False)
    fixture[4].write_bytes(b"changed site")
    with pytest.raises(UpgradeError):
        site.verify_site_context(reference)


def test_store_refuses_overwrite_and_bad_previous_bytes(fixture):
    context, reference, transaction, _ = persist(fixture)
    metadata = {str(fixture[4]): {"backup": str(transaction / "site.backup"), "sha256": site.sha(fixture[4])}}
    with pytest.raises(UpgradeError):
        site.store_site_context(context, transaction, metadata, transaction / "previous.json")
    (transaction / "previous.json").write_bytes(b"changed")
    with pytest.raises(UpgradeError):
        site.store_site_context(context, transaction, metadata, transaction / "previous.json")
    assert Path(reference["path"]).is_file()


def test_real_parser_validates_domain_include_and_conflicts_without_values():
    parser = (ROOT / "config/deploy/install_nginx.py").read_text("utf-8")
    source = "/etc/nginx/site.conf"
    current = "server {listen 443 ssl;server_name fixture.invalid;include /etc/nginx/autojobs.inc;}"
    # 使用实际解析器要求的固定片段路径。
    current = current.replace("/etc/nginx/autojobs.inc", "/etc/nginx/conf.d/autojobs.locations.inc")
    def invoke(text):
        dump = "# configuration file /etc/nginx/nginx.conf:\nhttp {include /etc/nginx/site.conf;}\n# configuration file " + source + ":\n" + text + "\n# configuration file /etc/nginx/conf.d/autojobs.locations.inc:\nlocation ^~ /autojobs/ {proxy_pass http://autojobs;}\n"
        packet = {"dump": dump, "current": text, "site": source, "domain": "fixture.invalid"}
        return subprocess.run([sys.executable, "-c", parser + "\n" + site.PARSER_PROGRAM],
                              input=json.dumps(packet).encode(), capture_output=True, check=False, timeout=15)
    result = invoke(current)
    assert result.returncode == 0 and json.loads(result.stdout) == {"valid": True}
    assert invoke(current.replace("fixture.invalid", "wrong.invalid")).returncode != 0
    assert invoke(current.replace("server_name", "location /autojobs/api/ {} server_name")).returncode != 0


@pytest.mark.parametrize("foreign", [False, True])
def test_graph_failure_cleans_only_own_container(tmp_path, monkeypatch, foreign):
    parser = ROOT / "config/deploy/install_nginx.py"
    write(tmp_path / "install_nginx.py", parser.read_bytes())
    image = "sha256:" + "a" * 64
    monkeypatch.setattr(site, "verify_payload", lambda bundle: {"files": {"install_nginx.py": {"sha256": site.sha(parser)}}})
    marker = []
    calls = []
    def inspect(reference):
        if reference == image:
            return {"Id": image}
        return {"Image": image, "Config": {"Labels": {"com.autojobs.site-check": "foreign" if foreign else marker[0]}}}
    def run(arguments, **kwargs):
        calls.append(arguments)
        if "--entrypoint" in arguments:
            marker.append(arguments[arguments.index("--label") + 1].split("=", 1)[1])
            raise UpgradeError("synthetic timeout")
        if "ps" in arguments:
            return "fixture-container"
        return ""
    monkeypatch.setattr(site, "inspect", inspect)
    monkeypatch.setattr(site, "run", run)
    with pytest.raises(UpgradeError):
        site._validate_graph(tmp_path, image, "dump", "current", "/site", "fixture.invalid")
    removed = any("rm" in arguments for arguments in calls)
    assert removed is not foreign


def test_parser_tamper_prevents_any_container_execution(tmp_path, monkeypatch):
    write(tmp_path / "install_nginx.py", b"unsafe synthetic replacement")
    image = "sha256:" + "a" * 64
    monkeypatch.setattr(site, "inspect", lambda image: {"Id": image})
    monkeypatch.setattr(site, "verify_payload", lambda bundle: {"files": {"install_nginx.py": {"sha256": "0" * 64}}})
    calls = []
    monkeypatch.setattr(site, "run", lambda *args, **kwargs: calls.append(args))
    with pytest.raises(UpgradeError):
        site._validate_graph(tmp_path, image, "dump", "current", "/site", "fixture.invalid")
    assert calls == []
