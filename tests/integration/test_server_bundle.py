"""离线服务器包的文件边界；Docker 导出和 Git 元数据仅在本测试中替换。"""

from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import shutil
import subprocess
import tarfile
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).resolve().parents[2]
spec = importlib.util.spec_from_file_location(
    "server_bundle_builder", ROOT / "scripts/build_server_bundle.py"
)
assert spec is not None and spec.loader is not None
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)


@pytest.fixture
def inputs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    repository = tmp_path / "repository"
    templates = repository / "config/deploy"
    templates.mkdir(parents=True)
    for name in builder.DEPLOY_FILES:
        (templates / name).write_text(
            "synthetic public deployment template\n", encoding="utf-8"
        )
    (templates / ".env.shared").write_text(
        "SYNTHETIC_PRIVATE_PASSWORD=not_for_export", encoding="utf-8"
    )
    (repository / "registration.dpapi").write_bytes(b"synthetic local identity")
    frontend = tmp_path / "dist"
    (frontend / "assets").mkdir(parents=True)
    (frontend / "index.html").write_text('<div id="app"></div>', encoding="utf-8")
    (frontend / "assets/app.js").write_text(
        "export const version = 1;", encoding="utf-8"
    )
    (frontend / "assets/app.css").write_text("body { margin: 0; }", encoding="utf-8")
    public = repository / "apps/frontend/public/documents"
    public.mkdir(parents=True)
    payload = b"# Public guide\n"
    (public / "guide.md").write_bytes(payload)
    (public / "catalog.json").write_text(json.dumps({"version": "2.1.1", "items": [{
        "filename": "guide.md", "size_bytes": len(payload), "sha256": hashlib.sha256(payload).hexdigest(),
    }]}), encoding="utf-8")
    shutil.copytree(public, frontend / "documents")
    monkeypatch.setattr(builder, "ROOT", repository)
    calls: list[list[str]] = []

    def fake_command(arguments: list[str], *, timeout: int = 60) -> str:
        calls.append(arguments)
        if len(arguments) == 3 and arguments[1].endswith("build_document_center.py") and arguments[2] == "--check":
            return "synthetic document source check boundary"
        if arguments[:3] == ["docker", "image", "inspect"]:
            return json.dumps(
                {
                    "id": "sha256:" + "a" * 64,
                    "os": "linux",
                    "architecture": "amd64",
                    "tags": ["autojobs-server:test-release"],
                }
            )
        if arguments[:3] == ["docker", "image", "save"]:
            Path(arguments[4]).write_bytes(b"synthetic Docker export boundary")
            return ""
        if arguments == ["git", "rev-parse", "HEAD"]:
            return "b" * 40
        if arguments[:2] == ["git", "status"]:
            return "?? file-not-to-export.txt\n"
        raise AssertionError(f"unexpected command: {arguments[0]}")

    monkeypatch.setattr(builder, "run_command", fake_command)
    return {
        "output": tmp_path / "release",
        "image": "autojobs-server:test-release",
        "frontend_dir": frontend,
        "calls": calls,
        "command": fake_command,
    }


def build(inputs: dict[str, Any]) -> tuple[Path, Path]:
    return builder.build_bundle(
        **{name: inputs[name] for name in ("output", "image", "frontend_dir")}
    )


def test_bundle_allowlist_manifest_and_archive_match(inputs: dict[str, Any]) -> None:
    archive, checksum = build(inputs)
    output = inputs["output"]
    manifest = json.loads((output / "manifest.json").read_text(encoding="utf-8"))
    expected = set(builder.DEPLOY_FILES) | {
        "server-image.tar",
        "frontend/index.html",
        "frontend/assets/app.js",
        "frontend/assets/app.css",
        "frontend/documents/catalog.json",
        "frontend/documents/guide.md",
    }
    assert set(manifest["files"]) == expected
    assert manifest["source"]["base_commit"] == "b" * 40
    assert manifest["source"]["working_tree_dirty"] is True
    assert manifest["image"]["platform"] == "linux/amd64"
    for relative, record in manifest["files"].items():
        content = (output / relative).read_bytes()
        assert record == {
            "sha256": hashlib.sha256(content).hexdigest(),
            "size": len(content),
        }
    assert (
        checksum.read_text().split()[0]
        == hashlib.sha256(archive.read_bytes()).hexdigest()
    )
    # 部分校验器会把CR当作文件名的一部分；检查原始字节，避免read_text掩盖差异。
    assert checksum.read_bytes() == (
        f"{hashlib.sha256(archive.read_bytes()).hexdigest()}  {archive.name}\n".encode()
    )
    with tarfile.open(archive, "r:gz") as package:
        created_at = int(datetime.fromisoformat(manifest["created_at"]).timestamp())
        assert created_at > 0
        assert all(member.mtime == created_at for member in package.getmembers())
        files = [member for member in package.getmembers() if member.isfile()]
        assert {member.name for member in files} == {
            "release/" + name for name in expected | {"manifest.json"}
        }
        for member in files:
            stream = package.extractfile(member)
            assert stream is not None
            assert stream.read() == (output.parent / member.name).read_bytes()
            assert member.mode == 0o644 and member.uid == 0
        assert all(
            not member.issym() and not member.islnk() for member in package.getmembers()
        )
    assert not any(
        path.name.startswith(".autojobs-server-") for path in output.parent.iterdir()
    )


@pytest.mark.parametrize("case", ["missing", "modified", "unlisted", "source_modified"])
def test_document_assets_must_match_public_catalog(inputs: dict[str, Any], case: str) -> None:
    documents = inputs["frontend_dir"] / "documents"
    if case == "missing":
        (documents / "guide.md").unlink()
    elif case == "modified":
        (documents / "guide.md").write_bytes(b"changed doc")
    elif case == "unlisted":
        (documents / "extra.js").write_bytes(b"unregistered doc")
    else:
        (builder.ROOT / "apps/frontend/public/documents/guide.md").write_bytes(b"changed source")
    with pytest.raises(ValueError):
        build(inputs)
    assert inputs["calls"] == []
    assert not inputs["output"].exists()


def test_stale_maintained_document_sources_block_export(inputs: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    original = inputs["command"]

    def stale(arguments: list[str], *, timeout: int = 60) -> str:
        if len(arguments) == 3 and arguments[1].endswith("build_document_center.py"):
            raise ValueError("maintained sources changed")
        return original(arguments, timeout=timeout)

    monkeypatch.setattr(builder, "run_command", stale)
    with pytest.raises(ValueError, match="maintained sources changed"):
        build(inputs)
    assert inputs["calls"] == []
    assert not inputs["output"].exists()


@pytest.mark.parametrize(
    "relative",
    [
        ".env",
        "assets/site.pem",
        "assets/private.key.js",
        "assets/registration.dpapi",
        "assets/credentials.json",
        "database.sqlite3",
        "assets/app.js.map",
        ".git/config",
    ],
)
def test_rejects_polluted_frontend_before_export(
    inputs: dict[str, Any], relative: str
) -> None:
    contamination = inputs["frontend_dir"] / relative
    contamination.parent.mkdir(parents=True, exist_ok=True)
    contamination.write_text("synthetic secret", encoding="utf-8")
    with pytest.raises(ValueError):
        build(inputs)
    assert inputs["calls"] == []
    assert not inputs["output"].exists()


def test_private_key_inside_allowed_asset_is_rejected(inputs: dict[str, Any]) -> None:
    (inputs["frontend_dir"] / "assets/app.js").write_text(
        "-----BEGIN PRIVATE KEY-----\nsynthetic-key\n-----END PRIVATE KEY-----",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="私钥"):
        build(inputs)
    assert not inputs["output"].exists()
    assert not any(call[:3] == ["docker", "image", "save"] for call in inputs["calls"])


@pytest.mark.parametrize("target", ["directory", "archive", "checksum"])
def test_existing_delivery_preserved(inputs: dict[str, Any], target: str) -> None:
    output = inputs["output"]
    if target == "directory":
        output.mkdir()
        preserved = output / "existing.txt"
    else:
        suffix = ".tar.gz" if target == "archive" else ".SHA256SUMS.txt"
        preserved = output.parent / (output.name + suffix)
    preserved.write_bytes(b"preserve this existing artifact")
    with pytest.raises(ValueError, match="已存在"):
        build(inputs)
    assert preserved.read_bytes() == b"preserve this existing artifact"
    assert inputs["calls"] == []


@pytest.mark.parametrize(
    "platform", [{"os": "windows"}, {"architecture": "arm64"}, {"tags": []}]
)
def test_incompatible_image_refused(
    inputs: dict[str, Any], monkeypatch: pytest.MonkeyPatch, platform: dict[str, Any]
) -> None:
    original = inputs["command"]

    def incompatible(arguments: list[str], *, timeout: int = 60) -> str:
        result = original(arguments, timeout=timeout)
        if arguments[:3] == ["docker", "image", "inspect"]:
            metadata = json.loads(result)
            metadata.update(platform)
            return json.dumps(metadata)
        return result

    monkeypatch.setattr(builder, "run_command", incompatible)
    with pytest.raises(ValueError, match="Linux amd64"):
        build(inputs)
    assert not inputs["output"].exists()


def test_image_tag_change_during_export_refused(
    inputs: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    original = inputs["command"]
    inspected = 0

    def changed(arguments: list[str], *, timeout: int = 60) -> str:
        nonlocal inspected
        result = original(arguments, timeout=timeout)
        if arguments[:3] == ["docker", "image", "inspect"]:
            inspected += 1
            metadata = json.loads(result)
            metadata["id"] = "sha256:" + ("a" if inspected == 1 else "c") * 64
            return json.dumps(metadata)
        return result

    monkeypatch.setattr(builder, "run_command", changed)
    with pytest.raises(ValueError, match="标签发生变化"):
        build(inputs)
    assert not inputs["output"].exists()
    assert not inputs["output"].with_suffix(".tar.gz").exists()


def test_failed_export_leaves_no_delivery(
    inputs: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    original = inputs["command"]

    def failing(arguments: list[str], *, timeout: int = 60) -> str:
        if arguments[:3] == ["docker", "image", "save"]:
            Path(arguments[4]).write_bytes(b"partial export")
            raise ValueError("Docker export failed")
        return original(arguments, timeout=timeout)

    monkeypatch.setattr(builder, "run_command", failing)
    with pytest.raises(ValueError, match="failed"):
        build(inputs)
    assert not inputs["output"].exists()
    assert not any(
        path.name.startswith(".autojobs-server-")
        for path in inputs["output"].parent.iterdir()
    )


def test_missing_index_is_refused(inputs: dict[str, Any]) -> None:
    (inputs["frontend_dir"] / "index.html").unlink()
    with pytest.raises(ValueError, match="index.html"):
        build(inputs)
    assert inputs["calls"] == []


def test_output_inside_frontend_is_refused(inputs: dict[str, Any]) -> None:
    inputs["output"] = inputs["frontend_dir"] / "new-release"
    with pytest.raises(ValueError, match="输入目录内"):
        build(inputs)
    assert inputs["calls"] == []


def test_directory_link_is_rejected(inputs: dict[str, Any], tmp_path: Path) -> None:
    external = tmp_path / "external"
    external.mkdir()
    (external / "private.js").write_text("synthetic external file", encoding="utf-8")
    link = inputs["frontend_dir"] / "linked-assets"
    if os.name == "nt":
        result = subprocess.run(
            ["cmd", "/c", "mklink", "/J", str(link), str(external)],
            capture_output=True,
            check=False,
        )
        assert result.returncode == 0
    else:
        link.symlink_to(external, target_is_directory=True)
    with pytest.raises(ValueError, match="符号链接|重解析点"):
        build(inputs)
    assert (external / "private.js").read_text() == "synthetic external file"
    assert inputs["calls"] == []


def test_docker_errors_do_not_echo_raw_output(monkeypatch: pytest.MonkeyPatch) -> None:
    def failure(*args: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(
            args[0], 7, "SYNTHETIC_SECRET", "SYNTHETIC_SECRET"
        )

    monkeypatch.setattr(subprocess, "run", failure)
    with pytest.raises(ValueError, match="退出码 7") as failure_info:
        builder.run_command(["docker", "image", "inspect", "test:release"])
    assert "SYNTHETIC_SECRET" not in str(failure_info.value)


def test_failed_checksum_publish_preserves_existing_file(
    inputs: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    original_link = os.link
    checksum = inputs["output"].parent / "release.SHA256SUMS.txt"

    def conflicting_link(source: Path, destination: Path) -> None:
        if destination == checksum:
            destination.write_bytes(b"existing checksum published by another process")
        original_link(source, destination)

    monkeypatch.setattr(os, "link", conflicting_link)
    with pytest.raises(FileExistsError):
        build(inputs)
    assert checksum.read_bytes() == b"existing checksum published by another process"
    assert not inputs["output"].exists()
    assert not inputs["output"].with_suffix(".tar.gz").exists()
