from __future__ import annotations

import io
import json
import stat
import zipfile
from pathlib import Path

import pytest

from autojobs_protocol.artifacts import (
    PackageError,
    PackageManifest,
    extract_package,
    make_script_package,
    validate_package,
)


def zipped(entries: dict[str, str], *, compressed: bool = False) -> bytes:
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", compression=8 if compressed else 0) as archive:
        archive.writestr("autojobs.json", json.dumps({"entrypoint": "main.py"}))
        archive.writestr("main.py", "print('ok')")
        for name, content in entries.items():
            archive.writestr(name, content)
    return stream.getvalue()


def test_script_package_roundtrip_and_safe_extract(tmp_path: Path) -> None:
    package = make_script_package(b"print('ok')", "main.py")
    assert validate_package(package).entrypoint == "main.py"
    assert extract_package(package, tmp_path / "new").entrypoint == "main.py"
    assert (tmp_path / "new/main.py").read_bytes() == b"print('ok')"
    with pytest.raises(PackageError):
        extract_package(package, tmp_path / "new")


@pytest.mark.parametrize("name", ["../escape.py", "/absolute.py", "C:/absolute.py", "a\\b.py", "CON.py", "aux", "a./b.py", "a /b.py", "a:b", "a//b", "a/./b", "a\x01/b", "NUL.txt", "com1.py", "../main.py"])
def test_unsafe_names_rejected_on_every_platform(name: str) -> None:
    package = zipped({name.replace("\\", "/"): "bad"})
    if "\\" in name:
        package = package.replace(name.replace("\\", "/").encode(), name.encode())
    with pytest.raises(PackageError):
        validate_package(package)


def test_case_collision_and_file_directory_collision() -> None:
    for entries in ({"MAIN.py": "x"}, {"a": "x", "a/b.py": "x"}):
        with pytest.raises(PackageError):
            validate_package(zipped(entries))


def test_bomb_and_symlink() -> None:
    with pytest.raises(PackageError):
        validate_package(zipped({"huge": "0" * 1000000}, compressed=True))
    stream = io.BytesIO(zipped({}))
    with zipfile.ZipFile(stream, "a") as archive:
        entry = zipfile.ZipInfo("link")
        entry.create_system = 3
        entry.external_attr = (stat.S_IFLNK | 0o777) << 16
        archive.writestr(entry, "main.py")
    with pytest.raises(PackageError):
        validate_package(stream.getvalue())


@pytest.mark.parametrize("raw", [b"", b"notzip", b"PK\x03\x04bad"])
def test_malformed_archive(raw: bytes) -> None:
    with pytest.raises(PackageError):
        validate_package(raw)


@pytest.mark.parametrize("requirements", [["https://host/file"], ["thing @ https://host/file"], ["thing[extra]"]])
def test_unsafe_dependency_source(requirements: list[str]) -> None:
    with pytest.raises(ValueError):
        PackageManifest(entrypoint="main.py", requirements=requirements)


def test_duplicate_manifest_fields_and_missing_entrypoint() -> None:
    for metadata in ('{"entrypoint":"main.py","entrypoint":"other.py"}', '{"entrypoint":"other.py"}'):
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w") as archive:
            archive.writestr("autojobs.json", metadata)
            archive.writestr("main.py", "pass")
        with pytest.raises(PackageError):
            validate_package(stream.getvalue())


def test_crc_corruption_is_rejected_before_extraction() -> None:
    package = make_script_package(b"print('unique-body')", "main.py")
    corrupted = package.replace(b"unique-body", b"broken-body")
    with pytest.raises(PackageError):
        validate_package(corrupted)
