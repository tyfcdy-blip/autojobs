"""旧系统引导边界测试；真实 Docker 和 Python 3.6 链路由隔离验证器覆盖。"""

from __future__ import annotations

import ast
import hashlib
import io
import json
import subprocess
import sys
import tarfile
from pathlib import Path, PurePosixPath
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "config/deploy"))
import install_container as bootstrap


@pytest.fixture
def bundle(tmp_path: Path) -> Path:
    records = {}
    for name in bootstrap.REQUIRED:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"synthetic public fixture")
        records[name] = {
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "size": path.stat().st_size,
        }
    (tmp_path / "manifest.json").write_text(
        json.dumps(
            {
                "format_version": 1,
                "files": records,
                "image": {"platform": "linux/amd64", "tag": "autojobs:test"},
            }
        ),
        encoding="utf-8",
    )
    return tmp_path


def test_old_python_syntax_and_no_new_stdlib_imports() -> None:
    source = (ROOT / "config/deploy/install_container.py").read_text("utf-8")
    tree = ast.parse(source, feature_version=(3, 6))
    names = [node.module for node in ast.walk(tree) if isinstance(node, ast.ImportFrom)]
    assert "__future__" not in names
    assert "dataclasses" not in names
    assert "install_server" not in names
    assert "install_support" not in names
    assert b"\r" not in (ROOT / "config/deploy/install-container.sh").read_bytes()
    launcher = (ROOT / "config/deploy/install-container.sh").read_text("utf-8")
    assert "export PYTHONIOENCODING=utf-8" in launcher
    assert launcher.index("export PYTHONIOENCODING=utf-8") < launcher.index("exec python3")


def test_verified_payload_and_tampered_file(bundle: Path) -> None:
    assert bootstrap.verify_payload(bundle)["image"]["tag"] == "autojobs:test"
    (bundle / "install_server.py").write_bytes(b"corrupt")
    with pytest.raises(bootstrap.BootstrapError, match="不一致"):
        bootstrap.verify_payload(bundle)


@pytest.mark.parametrize(
    "name", ["../outside", "/outside", "folder//file", "folder/../outside", "x\\y", ""]
)
def test_manifest_path_escape_rejected(bundle: Path, name: str) -> None:
    manifest = json.loads((bundle / "manifest.json").read_text())
    manifest["files"][name] = {"sha256": "a" * 64, "size": 0}
    (bundle / "manifest.json").write_text(json.dumps(manifest))
    with pytest.raises(bootstrap.BootstrapError, match="非法路径"):
        bootstrap.verify_payload(bundle)


@pytest.mark.parametrize(
    "value", [None, [], {"format_version": 2}, {"format_version": 1, "files": {}}]
)
def test_manifest_structure_rejected(bundle: Path, value: object) -> None:
    (bundle / "manifest.json").write_text(json.dumps(value))
    with pytest.raises(bootstrap.BootstrapError):
        bootstrap.verify_payload(bundle)


@pytest.mark.parametrize(
    "record",
    [
        {"size": True, "sha256": "a" * 64},
        {"size": -1, "sha256": "a" * 64},
        {"size": 2, "sha256": "bad"},
        None,
    ],
)
def test_invalid_checksum_record_rejected(bundle: Path, record: object) -> None:
    manifest = json.loads((bundle / "manifest.json").read_text())
    manifest["files"]["install_server.py"] = record
    (bundle / "manifest.json").write_text(json.dumps(manifest))
    with pytest.raises(bootstrap.BootstrapError, match="校验字段"):
        bootstrap.verify_payload(bundle)


def test_symlink_refused_before_read(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    source = tmp_path / "link"
    monkeypatch.setattr(Path, "is_symlink", lambda path: path == source)
    with pytest.raises(bootstrap.BootstrapError, match="符号链接"):
        bootstrap.plain_path(str(source))


def test_clean_environment_retains_plugin_location(monkeypatch: pytest.MonkeyPatch) -> None:
    for key in (
        "DOCKER_HOST",
        "DOCKER_CONTEXT",
        "DOCKER_TLS_VERIFY",
        "DOCKER_CERT_PATH",
        "AUTOJOBS_SECRET",
        "COMPOSE_FILE",
    ):
        monkeypatch.setenv(key, "synthetic")
    monkeypatch.setenv("DOCKER_CONFIG", "/tmp/isolated/docker-config")
    clean = bootstrap.clean_environment()
    assert clean["DOCKER_CONFIG"] == "/tmp/isolated/docker-config"
    assert not any(
        key in clean
        for key in (
            "DOCKER_HOST",
            "DOCKER_CONTEXT",
            "DOCKER_TLS_VERIFY",
            "DOCKER_CERT_PATH",
            "AUTOJOBS_SECRET",
            "COMPOSE_FILE",
        )
    )


def test_command_uses_compatible_api_and_hides_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(arguments: list[str], **kwargs: object) -> subprocess.CompletedProcess:
        assert kwargs["universal_newlines"] is True
        assert "capture_output" not in kwargs and "text" not in kwargs
        assert kwargs["timeout"] == 120
        return subprocess.CompletedProcess(arguments, 7, "SYNTHETIC_SECRET", "SYNTHETIC_SECRET")

    monkeypatch.setattr(bootstrap.subprocess, "run", fail)
    with pytest.raises(bootstrap.BootstrapError, match="退出码 7") as error:
        bootstrap.command(["docker", "version"])
    assert "SYNTHETIC_SECRET" not in str(error.value)


def test_compose_discovery_honors_client_metadata(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    plugin = tmp_path / "docker-compose"
    plugin.write_text("synthetic executable")
    monkeypatch.setattr(
        bootstrap, "command", lambda _: json.dumps([{"Name": "compose", "Path": str(plugin)}])
    )
    monkeypatch.setattr(bootstrap.os, "access", lambda *_: True)
    assert bootstrap.compose_plugin(["docker"]) == str(plugin.resolve())


def test_compose_discovery_uses_config_fallback(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    plugin = tmp_path / "cli-plugins/docker-compose"
    plugin.parent.mkdir()
    plugin.write_text("synthetic executable")
    monkeypatch.setenv("DOCKER_CONFIG", str(tmp_path))
    monkeypatch.setattr(bootstrap, "command", lambda _: "null")
    monkeypatch.setattr(bootstrap.os, "access", lambda *_: True)
    assert bootstrap.compose_plugin(["docker"]) == str(plugin.resolve())


@pytest.mark.parametrize(
    "mounts",
    [[], [{"Destination": "/etc/nginx/conf.d", "Type": "volume", "Source": "anything"}], {}],
)
def test_nginx_mounts_fail_closed(
    monkeypatch: pytest.MonkeyPatch, mounts: object, tmp_path: Path
) -> None:
    monkeypatch.setattr(bootstrap, "command", lambda _: json.dumps(mounts))
    with pytest.raises(bootstrap.BootstrapError):
        bootstrap.nginx_directories(["docker"], "nginx", tmp_path, tmp_path)


def test_container_mounts_are_explicit_and_no_host_config(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("SSL_CERT_FILE", raising=False)
    monkeypatch.setenv("DOCKER_CONFIG", "/sensitive/host/docker")
    options = SimpleNamespace(
        bundle_dir=PurePosixPath("/srv/autojobs/release"), proxy_network="fixture-proxy"
    )
    base = bootstrap.container_arguments(
        ["docker", "--host=unix:///var/run/docker.sock"],
        options,
        "/usr/bin/docker",
        "/opt/compose/docker-compose",
        ["/srv/nginx/conf.d", "/srv/nginx/html"],
    )
    mounts = [base[index + 1] for index, value in enumerate(base) if value == "--mount"]
    assert len(mounts) == 6
    assert "type=bind,source=/srv/autojobs/release,target=/srv/autojobs/release" in mounts
    assert "type=bind,source=/usr/bin/docker,target=/usr/local/bin/docker,readonly" in mounts
    assert (
        "type=bind,source=/opt/compose/docker-compose,target=/root/.docker/cli-plugins/docker-compose,readonly"
        in mounts
    )
    assert "--privileged" not in base and "--cap-drop" not in base
    assert "label=disable" in base and "--read-only" in base
    assert base[base.index("--user") + 1] == "0:0"
    assert not any("DOCKER_CONFIG" in argument or "source=/," in argument for argument in base)


def test_ca_is_one_readonly_file(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    certificate = tmp_path / "ca.pem"
    certificate.write_text("synthetic certificate")
    monkeypatch.setenv("SSL_CERT_FILE", str(certificate))
    options = SimpleNamespace(bundle_dir=tmp_path, proxy_network="fixture-proxy")
    base = bootstrap.container_arguments(["docker"], options, "/usr/bin/docker", "/opt/compose", [])
    assert f"type=bind,source={certificate},target=/tmp/autojobs-install-ca.pem,readonly" in base
    assert "SSL_CERT_FILE=/tmp/autojobs-install-ca.pem" in base


def test_image_identity_checks_content_not_storage_specific_id(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    expected = {"config": {"User": "10001"}, "rootfs": {"diff_ids": ["sha256:" + "a" * 64]}}
    with tarfile.open(tmp_path / "server-image.tar", "w") as archive:
        for name, value in (
            ("manifest.json", [{"RepoTags": ["autojobs:test"], "Config": "config.json"}]),
            ("config.json", expected),
        ):
            content = json.dumps(value).encode()
            member = tarfile.TarInfo(name)
            member.size = len(content)
            archive.addfile(member, io.BytesIO(content))
    actual = {
        "Os": "linux",
        "Architecture": "amd64",
        "Id": "sha256:" + "b" * 64,
        "RootFS": {"Layers": expected["rootfs"]["diff_ids"]},
        "Config": expected["config"],
    }
    monkeypatch.setattr(bootstrap, "command", lambda _: json.dumps([actual]))
    assert bootstrap.image_identity(["docker"], tmp_path, "autojobs:test") == actual["Id"]
    actual["Config"] = {"User": "0"}
    with pytest.raises(bootstrap.BootstrapError, match="启动配置"):
        bootstrap.image_identity(["docker"], tmp_path, "autojobs:test")


def test_parser_preserves_installer_defaults_and_rejects_unsafe_name() -> None:
    parsed = bootstrap.arguments(["check"])
    assert parsed.proxy_network == "basic_basic_net"
    assert parsed.public_url == "https://ai.muyaju.net/autojobs/"
    assert parsed.nginx_root == Path("/mnt/docker/basic/nginx")
    with pytest.raises(bootstrap.BootstrapError, match="非法字符"):
        bootstrap.arguments(["install", "--nginx-container=--privileged"])


def test_install_requires_tty_before_docker_calls(
    monkeypatch: pytest.MonkeyPatch, bundle: Path
) -> None:
    monkeypatch.setattr(bootstrap.sys, "platform", "linux")
    monkeypatch.setattr(bootstrap.os, "geteuid", lambda: 0, raising=False)
    monkeypatch.setattr(bootstrap.stat, "S_ISSOCK", lambda _: True)
    monkeypatch.setattr(bootstrap, "SOCKET", str(bundle / "install.sh"))
    monkeypatch.setattr(bootstrap.sys, "stdin", SimpleNamespace(isatty=lambda: False))
    monkeypatch.setattr(bootstrap, "command", lambda _: pytest.fail("Must not invoke Docker"))
    with pytest.raises(bootstrap.BootstrapError, match="交互终端"):
        bootstrap.bootstrap(bootstrap.arguments(["install", "--bundle-dir", str(bundle)]))


@pytest.mark.parametrize(
    "root",
    ["/", "/etc", "/etc/nginx", "/var/lib/docker", "/var/lib/docker/volumes", "/root/private"],
)
def test_broad_nginx_authorization_rejected_without_docker(
    monkeypatch: pytest.MonkeyPatch, root: str
) -> None:
    monkeypatch.setattr(bootstrap, "Path", PurePosixPath)
    monkeypatch.setattr(bootstrap, "plain_path", lambda value, **_: PurePosixPath(value))
    monkeypatch.setattr(
        bootstrap, "command", lambda _: pytest.fail("Must reject before inspecting Docker")
    )
    with pytest.raises(bootstrap.BootstrapError, match="授权根"):
        bootstrap.nginx_directories(
            ["docker"], "nginx", PurePosixPath(root), PurePosixPath("/srv/autojobs/release")
        )


@pytest.mark.parametrize(
    "configuration,html,bundle",
    [
        ("/srv/outside/conf", "/srv/nginx/html", "/srv/autojobs/release"),
        ("/srv/nginx", "/srv/nginx/html", "/srv/autojobs/release"),
        ("/srv/nginx/conf", "/srv/nginx/conf", "/srv/autojobs/release"),
        ("/srv/nginx/conf", "/srv/nginx/conf/html", "/srv/autojobs/release"),
        ("/srv/nginx/conf/html", "/srv/nginx/conf", "/srv/autojobs/release"),
        ("/srv/nginx/conf", "/srv/nginx/html", "/srv/nginx/conf/bundle"),
        ("/srv/nginx/conf", "/srv/nginx/html", "/srv/nginx"),
        ("/srv/nginx/conf", "/srv/nginx/html", "/srv/nginx/html"),
    ],
)
def test_nginx_sources_outside_root_or_overlapping_fail(
    monkeypatch: pytest.MonkeyPatch, configuration: str, html: str, bundle: str
) -> None:
    monkeypatch.setattr(bootstrap, "Path", PurePosixPath)
    monkeypatch.setattr(bootstrap, "plain_path", lambda value, **_: PurePosixPath(value))
    mounts = [
        {"Destination": "/etc/nginx/conf.d", "Type": "bind", "Source": configuration},
        {"Destination": "/etc/nginx/html", "Type": "bind", "Source": html},
    ]
    monkeypatch.setattr(bootstrap, "command", lambda _: json.dumps(mounts))
    with pytest.raises(bootstrap.BootstrapError):
        bootstrap.nginx_directories(
            ["docker"], "nginx", PurePosixPath("/srv/nginx"), PurePosixPath(bundle)
        )


def test_authorized_volume_children_are_allowed(monkeypatch: pytest.MonkeyPatch) -> None:
    root = PurePosixPath("/var/lib/docker/volumes/isolated-fixture/_data")
    configuration, html, bundle = (root / name for name in ("conf", "html", "bundle"))
    monkeypatch.setattr(bootstrap, "Path", PurePosixPath)
    monkeypatch.setattr(bootstrap, "plain_path", lambda value, **_: PurePosixPath(value))
    mounts = [
        {"Destination": "/etc/nginx/conf.d", "Type": "bind", "Source": str(configuration)},
        {"Destination": "/etc/nginx/html", "Type": "bind", "Source": str(html)},
    ]
    monkeypatch.setattr(bootstrap, "command", lambda _: json.dumps(mounts))
    assert bootstrap.nginx_directories(["docker"], "nginx", root, bundle) == [
        str(configuration),
        str(html),
    ]


@pytest.mark.parametrize("exit_code", [0, 7])
def test_wrapper_root_not_forwarded_and_child_exit_propagated(
    monkeypatch: pytest.MonkeyPatch, bundle: Path, exit_code: int
) -> None:
    monkeypatch.setattr(bootstrap.sys, "platform", "linux")
    monkeypatch.setattr(bootstrap.os, "geteuid", lambda: 0, raising=False)
    monkeypatch.setattr(bootstrap.stat, "S_ISSOCK", lambda _: True)
    monkeypatch.setattr(bootstrap, "SOCKET", str(bundle / "install.sh"))
    monkeypatch.setattr(bootstrap.shutil, "which", lambda _: "/usr/bin/docker")
    monkeypatch.setattr(bootstrap, "executable", lambda value: value)
    monkeypatch.setattr(bootstrap, "compose_plugin", lambda _: "/usr/bin/docker-compose")
    monkeypatch.setattr(bootstrap, "nginx_directories", lambda *_: [])
    monkeypatch.setattr(bootstrap, "container_arguments", lambda *_: ["docker", "run"])
    monkeypatch.setattr(bootstrap, "image_identity", lambda *_: "sha256:" + "f" * 64)
    monkeypatch.setattr(bootstrap, "command", lambda *_, **__: "")
    captured = []

    def child(arguments: list[str], **_: object) -> int:
        captured.extend(arguments)
        return exit_code

    monkeypatch.setattr(bootstrap.subprocess, "call", child)
    assert (
        bootstrap.bootstrap(
            bootstrap.arguments(
                ["check", "--bundle-dir", str(bundle), "--nginx-root", str(bundle / "nginx")]
            )
        )
        == exit_code
    )
    assert "--nginx-root" not in captured
    assert "--nginx-container" in captured


def test_probe_timeout_cleans_only_owned_container(monkeypatch: pytest.MonkeyPatch) -> None:
    marker, container, image = "a" * 32, "b" * 64, "sha256:" + "c" * 64
    name = "autojobs-install-probe-" + marker
    monkeypatch.setattr(bootstrap.uuid, "uuid4", lambda: SimpleNamespace(hex=marker))
    calls = []

    def command(arguments: list[str], timeout: int) -> str:
        calls.append(arguments)
        if "run" in arguments:
            assert timeout == 120
            assert arguments[-1].count("timeout=30") == 2
            assert arguments[arguments.index("--name") + 1] == name
            assert "autojobs.installer.probe=" + marker in arguments
            raise bootstrap.BootstrapError("synthetic probe timeout")
        assert timeout == 30
        if "ps" in arguments:
            return container
        if "inspect" in arguments:
            return json.dumps(
                {"name": "/" + name, "image": image, "labels": {"autojobs.installer.probe": marker}}
            )
        assert arguments == ["docker", "rm", "--force", container]
        return ""

    monkeypatch.setattr(bootstrap, "command", command)
    with pytest.raises(bootstrap.BootstrapError, match="兼容检查失败"):
        bootstrap.probe_runtime(["docker", "run", "--rm"], ["docker"], image)
    assert calls[-1] == ["docker", "rm", "--force", container]


@pytest.mark.parametrize("changed", ["name", "image", "labels"])
def test_probe_cleanup_refuses_wrong_ownership(
    monkeypatch: pytest.MonkeyPatch, changed: str
) -> None:
    marker, container, image = "a" * 32, "b" * 64, "sha256:" + "c" * 64
    name = "autojobs-install-probe-" + marker
    details = {"name": "/" + name, "image": image, "labels": {"autojobs.installer.probe": marker}}
    details[changed] = "other" if changed != "labels" else {"autojobs.installer.probe": "other"}

    def command(arguments: list[str], **_: object) -> str:
        if "ps" in arguments:
            return container
        if "inspect" in arguments:
            return json.dumps(details)
        pytest.fail("Must not delete another container")

    monkeypatch.setattr(bootstrap, "command", command)
    with pytest.raises(bootstrap.BootstrapError, match=name):
        bootstrap.cleanup_probe(["docker"], name, marker, image)


def test_probe_cleanup_skips_already_removed_container(monkeypatch: pytest.MonkeyPatch) -> None:
    def command(arguments: list[str], **_: object) -> str:
        assert "ps" in arguments
        return ""

    monkeypatch.setattr(bootstrap, "command", command)
    bootstrap.cleanup_probe(["docker"], "fixture", "marker", "image")


def test_probe_cleanup_handles_auto_remove_race(monkeypatch: pytest.MonkeyPatch) -> None:
    container = "d" * 64
    calls = []

    def command(arguments: list[str], **_: object) -> str:
        calls.append(arguments)
        if "inspect" in arguments:
            raise bootstrap.BootstrapError("already removed")
        assert "ps" in arguments
        return "" if "id=" + container in arguments else container

    monkeypatch.setattr(bootstrap, "command", command)
    bootstrap.cleanup_probe(["docker"], "fixture", "marker", "image")
    assert len(calls) == 3
