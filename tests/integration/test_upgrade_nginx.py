"""真实文件验证代理升级与回退；仅隔离Docker进程边界，不连接生产。"""

from __future__ import annotations

import ast
import hashlib
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "config/deploy"))
import upgrade_nginx as proxy
from upgrade_support import UpgradeError


def digest(content):
    return hashlib.sha256(content).hexdigest()


@pytest.fixture
def proxy_files(tmp_path):
    bundle = tmp_path / "bundle"
    bundle.mkdir()
    template = (ROOT / "config/deploy/nginx.shared.conf.template").read_text("utf-8")
    (bundle / "nginx.shared.conf.template").write_text(template, encoding="utf-8")
    installation_id = "a" * 32
    rendered = template.replace(
        "__AUTOJOBS_HTML_ROOT__", "/etc/nginx/html/autojobs/releases/" + installation_id
    )
    beginning = rendered.split("location = /autojobs/api/mcp/", 1)[0]
    ending = "location ^~ /autojobs/api/" + rendered.split("location ^~ /autojobs/api/", 1)[1]
    old = (beginning + ending).encode()
    snippet = tmp_path / "autojobs.locations.inc"
    snippet.write_bytes(old)
    site = tmp_path / "shared.conf"
    site.write_bytes(
        b"server { listen 443 ssl; server_name ai.muyaju.net;\n"
        b"location /other-project/ { proxy_pass http://other; }\n"
        b"include /etc/nginx/conf.d/autojobs.locations.inc; }\n"
    )
    state = {
        "installation_id": installation_id,
        "settings": {"nginx_container": "nginx-fixture"},
        "nginx": {
            "site": str(site), "snippet": str(snippet),
            "after_sha256": digest(site.read_bytes()), "snippet_sha256": digest(old),
        },
    }
    transaction = tmp_path / "transaction"
    transaction.mkdir()
    return state, {"site": site, "snippet": snippet}, bundle, transaction, rendered.encode()


def prepared(proxy_files):
    state, paths, bundle, transaction, _ = proxy_files
    return proxy.prepare_proxy(proxy.plan_proxy(state, paths, bundle), transaction)


def test_python36_syntax():
    ast.parse(
        (ROOT / "config/deploy/upgrade_nginx.py").read_text("utf-8"), feature_version=(3, 6)
    )


def test_legacy_template_matches_both_published_install_and_v11_packages():
    template = (ROOT / "config/deploy/nginx.shared.conf.template").read_text("utf-8")
    legacy = template.split("location = /autojobs/api/mcp/", 1)[0]
    legacy += "location ^~ /autojobs/api/" + template.split("location ^~ /autojobs/api/", 1)[1]
    # 已实读20261123 Installer-v2与20261128 Upgrade-1.1.0-r5原包，两者1460字节且摘要相同。
    assert len(legacy.encode()) == 1460
    assert digest(legacy.encode()) == "9dab9313c98f9e4ec11b39ab6483d656572fc9acf2fca02c163fe07a045a88c4"


@pytest.mark.parametrize("newline", [b"\n", b"\r\n"])
def test_success_adds_only_mcp_and_preserves_site(proxy_files, monkeypatch, newline):
    state, paths, _, _, expected = proxy_files
    old = paths["snippet"].read_bytes().replace(b"\n", newline)
    paths["snippet"].write_bytes(old)
    state["nginx"]["snippet_sha256"] = digest(old)
    site = paths["site"].read_bytes()
    commands = []
    monkeypatch.setattr(proxy, "run", lambda command: commands.append(command))
    record = prepared(proxy_files)
    assert paths["snippet"].read_bytes() == old
    proxy.apply_proxy(record)
    assert paths["snippet"].read_bytes() == expected.replace(b"\n", newline)
    assert Path(record["backup"]).read_bytes() == old
    assert paths["site"].read_bytes() == site
    assert commands == [
        proxy.DOCKER + ["exec", "nginx-fixture", "nginx", "-t"],
        proxy.DOCKER + ["exec", "nginx-fixture", "nginx", "-s", "reload"],
    ]
    proxy.verify_proxy(record)
    proxy.restore_proxy(record)
    assert paths["snippet"].read_bytes() == old
    assert paths["site"].read_bytes() == site


@pytest.mark.parametrize("extra", [
    b"\nlocation /another-project/ { return 200; }\n",
    b"\nlocation = /autojobs/api/mcp/ { return 200; }\n",
    b"\nlocation ^~ /autojobs/api/mcp/ { return 200; }\n",
])
def test_unknown_or_conflicting_registered_snippet_is_refused(proxy_files, extra):
    state, paths, bundle, _, _ = proxy_files
    modified = paths["snippet"].read_bytes() + extra
    paths["snippet"].write_bytes(modified)
    state["nginx"]["snippet_sha256"] = digest(modified)
    with pytest.raises(UpgradeError, match="托管片段"):
        proxy.plan_proxy(state, paths, bundle)
    assert paths["snippet"].read_bytes() == modified


def test_existing_registered_v2_snippet_is_idempotent(proxy_files, monkeypatch):
    state, paths, _, _, expected = proxy_files
    paths["snippet"].write_bytes(expected)
    state["nginx"]["snippet_sha256"] = digest(expected)
    record = prepared(proxy_files)
    monkeypatch.setattr(proxy, "run", lambda command: "")
    proxy.apply_proxy(record)
    proxy.apply_proxy(record)
    assert record["before_sha256"] == record["after_sha256"]
    assert paths["snippet"].read_bytes() == expected


@pytest.mark.parametrize("operation", ["apply_proxy", "restore_proxy"])
def test_identical_fragment_does_not_write_or_reload(proxy_files, monkeypatch, operation):
    state, paths, _, _, expected = proxy_files
    paths["snippet"].write_bytes(expected)
    state["nginx"]["snippet_sha256"] = digest(expected)
    record = prepared(proxy_files)
    before = {key: Path(record[key]).stat() for key in ("snippet", "site", "backup", "candidate")}

    def refuse_write(*args):
        pytest.fail("相同片段不得写入文件或调用Nginx命令")

    monkeypatch.setattr(proxy, "atomic", refuse_write)
    monkeypatch.setattr(proxy, "run", refuse_write)
    getattr(proxy, operation)(record)
    getattr(proxy, operation)(record)
    for key, original in before.items():
        current = Path(record[key]).stat()
        assert (current.st_ino, current.st_mtime_ns, current.st_size) == (
            original.st_ino, original.st_mtime_ns, original.st_size
        )
    assert paths["snippet"].read_bytes() == expected


@pytest.mark.parametrize("changed", ["site", "snippet", "backup", "candidate"])
@pytest.mark.parametrize("operation", ["apply_proxy", "restore_proxy", "verify_proxy"])
def test_identical_digest_still_rejects_changed_materials(
    proxy_files, monkeypatch, changed, operation
):
    state, paths, _, _, expected = proxy_files
    paths["snippet"].write_bytes(expected)
    state["nginx"]["snippet_sha256"] = digest(expected)
    record = prepared(proxy_files)
    assert record["before_sha256"] == record["after_sha256"]
    target = Path(record[changed])
    external = target.read_bytes() + b"# pending unrelated project change\n"
    target.write_bytes(external)

    def refuse_write(*args):
        pytest.fail("材料漂移时不得写入文件或调用Nginx命令")

    monkeypatch.setattr(proxy, "atomic", refuse_write)
    monkeypatch.setattr(proxy, "run", refuse_write)
    with pytest.raises(UpgradeError):
        getattr(proxy, operation)(record)
    assert target.read_bytes() == external


@pytest.mark.parametrize("point", ["-t", "reload"])
def test_nginx_failure_restores_exact_bytes(proxy_files, monkeypatch, point):
    _, paths, _, _, _ = proxy_files
    before = paths["snippet"].read_bytes()
    record = prepared(proxy_files)
    commands = []
    failed = False

    def command_run(command):
        nonlocal failed
        commands.append(command)
        if command[-1] == point and not failed:
            failed = True
            raise UpgradeError("synthetic failure")
        return ""

    monkeypatch.setattr(proxy, "run", command_run)
    with pytest.raises(UpgradeError, match="已恢复本轮"):
        proxy.apply_proxy(record)
    assert paths["snippet"].read_bytes() == before
    assert [command[-1] for command in commands[-2:]] == ["-t", "reload"]
    assert len(commands) == (3 if point == "-t" else 4)


def test_failed_restore_is_reported_as_unconfirmed(proxy_files, monkeypatch):
    record = prepared(proxy_files)

    def fail(command):
        raise UpgradeError("synthetic failure")

    monkeypatch.setattr(proxy, "run", fail)
    with pytest.raises(UpgradeError, match="回退未确认"):
        proxy.apply_proxy(record)
    assert proxy.sha(Path(record["snippet"])) == record["before_sha256"]


@pytest.mark.parametrize("changed", ["site", "snippet"])
def test_preflight_rejects_changed_registered_files(proxy_files, changed):
    state, paths, bundle, _, _ = proxy_files
    paths[changed].write_bytes(paths[changed].read_bytes() + b"# external change\n")
    with pytest.raises(UpgradeError):
        proxy.plan_proxy(state, paths, bundle)


def test_prepare_refuses_race_and_existing_backup(proxy_files):
    state, paths, bundle, transaction, _ = proxy_files
    plan = proxy.plan_proxy(state, paths, bundle)
    before = paths["snippet"].read_bytes()
    paths["snippet"].write_bytes(before + b"# race\n")
    with pytest.raises(UpgradeError, match="预检后"):
        proxy.prepare_proxy(plan, transaction)
    paths["snippet"].write_bytes(before)
    record = proxy.prepare_proxy(plan, transaction)
    with pytest.raises(UpgradeError, match="备份已存在"):
        proxy.prepare_proxy(plan, transaction)
    assert Path(record["backup"]).read_bytes() == before


@pytest.mark.parametrize("changed", ["site", "snippet", "backup", "candidate"])
@pytest.mark.parametrize("operation", ["apply_proxy", "restore_proxy", "verify_proxy"])
def test_changed_files_block_without_commands_or_overwrite(
    proxy_files, monkeypatch, changed, operation
):
    record = prepared(proxy_files)
    path = Path(record[changed])
    external = path.read_bytes() + b"# external modification\n"
    path.write_bytes(external)
    commands = []
    monkeypatch.setattr(proxy, "run", lambda command: commands.append(command))
    with pytest.raises(UpgradeError):
        getattr(proxy, operation)(record)
    assert path.read_bytes() == external
    assert not commands


def test_verify_rejects_unswitched_fragment(proxy_files):
    record = prepared(proxy_files)
    with pytest.raises(UpgradeError, match="不是已验证"):
        proxy.verify_proxy(record)


def test_invalid_template_and_path_claims_are_refused(proxy_files):
    state, paths, bundle, _, _ = proxy_files
    state["nginx"]["snippet"] += "-other"
    with pytest.raises(UpgradeError, match="路径"):
        proxy.plan_proxy(state, paths, bundle)
    state["nginx"]["snippet"] = str(paths["snippet"])
    (bundle / "nginx.shared.conf.template").write_text("location / {}", encoding="utf-8")
    with pytest.raises(UpgradeError, match="唯一"):
        proxy.plan_proxy(state, paths, bundle)
