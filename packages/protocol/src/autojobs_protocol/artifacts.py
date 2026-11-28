"""跨平台任务包边界；云端与 Windows 执行端共用同一套验证。"""

from __future__ import annotations

import io
import json
import re
import stat
import zipfile
from pathlib import Path, PureWindowsPath
from typing import Any, Literal

from packaging.requirements import Requirement
from pydantic import Field, field_validator

from autojobs_protocol.models import ProtocolModel
from autojobs_protocol.parameters import TaskParameter, validate_parameters

MAX_PACKAGE_BYTES = 20 * 1024 * 1024
MAX_UNPACKED_BYTES = 100 * 1024 * 1024
MAX_FILES = 1000


class PackageError(ValueError):
    """安全错误不包含包内未经信任的路径原文。"""


def _unique_fields(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    fields: dict[str, Any] = {}
    for key, value in pairs:
        if key in fields:
            raise PackageError("任务声明不允许重复字段。")
        fields[key] = value
    return fields


def relative_file(value: str) -> str:
    parts = value.split("/")
    if (not value or len(value) > 240 or "\\" in value or PureWindowsPath(value).drive
            or any(part in ("", ".", "..") for part in parts)):
        raise ValueError("包路径必须是规范相对路径。")
    for part in parts:
        if (part[-1] in " ." or any(ord(c) < 32 or c in '<>:"|?*' for c in part)
                or PureWindowsPath(part).is_reserved()):
            raise ValueError("包路径包含 Windows 不支持的名称。")
    return value


class PackageManifest(ProtocolModel):
    protocol_version: Literal["0.1"] = "0.1"
    entrypoint: str = Field(min_length=1, max_length=240)
    requirements: list[str] = Field(default_factory=list, max_length=256)
    required_files: list[str] = Field(default_factory=list, max_length=256)
    browser_executable: str | None = Field(default=None, max_length=2048)

    @field_validator("entrypoint")
    @classmethod
    def entry(cls, value: str) -> str:
        relative_file(value)
        if not value.lower().endswith(".py"):
            raise ValueError("入口必须是 Python 文件。")
        return value

    @field_validator("requirements")
    @classmethod
    def dependencies(cls, values: list[str]) -> list[str]:
        for value in values:
            requirement = Requirement(value)
            if requirement.url or requirement.extras or len(value) > 512:
                raise ValueError("依赖不支持 URL 或 extras。")
        return values

    @field_validator("required_files")
    @classmethod
    def files(cls, values: list[str]) -> list[str]:
        if any(not value.strip() or len(value) > 2048 or "\x00" in value for value in values):
            raise ValueError("固定文件路径无效。")
        return values

    @field_validator("browser_executable")
    @classmethod
    def browser(cls, value: str | None) -> str | None:
        if value is not None and not PureWindowsPath(value).is_absolute():
            raise ValueError("浏览器路径必须是 Windows 绝对路径。")
        return value


def _inspect(payload: bytes) -> tuple[zipfile.ZipFile, PackageManifest]:
    if not 0 < len(payload) <= MAX_PACKAGE_BYTES:
        raise PackageError("任务包超过 20 MiB 或为空。")
    archive = zipfile.ZipFile(io.BytesIO(payload))
    try:
        entries = archive.infolist()
        if not 1 <= len(entries) <= MAX_FILES:
            raise PackageError("任务包文件数超过 1000。")
        names: set[str] = set()
        files: set[str] = set()
        expanded = 0
        for entry in entries:
            # ZipInfo 在 Windows 上会规范化反斜杠并截断 NUL，先校验原名避免平台差异。
            if entry.orig_filename != entry.filename:
                raise PackageError("任务包包含非规范原始路径。")
            name = entry.filename[:-1] if entry.is_dir() else entry.filename
            relative_file(name)
            folded = name.casefold()
            if folded in names:
                raise PackageError("任务包包含大小写重名路径。")
            names.add(folded)
            if not entry.is_dir():
                files.add(folded)
            mode = (entry.external_attr >> 16) & 0xFFFF
            if (stat.S_IFMT(mode) not in (0, stat.S_IFREG, stat.S_IFDIR)
                    or entry.flag_bits & 1 or entry.compress_type not in (0, 8)):
                raise PackageError("任务包包含链接、加密文件或不支持的压缩格式。")
            expanded += entry.file_size
            if expanded > MAX_UNPACKED_BYTES or entry.file_size > max(1, entry.compress_size) * 200:
                raise PackageError("任务包解压大小或压缩比例超出限制。")
        for name in names:
            if any("/".join(name.split("/")[:i]) in files for i in range(1, len(name.split("/")))):
                raise PackageError("任务包文件与目录冲突。")
        if "autojobs.json" not in archive.namelist():
            raise PackageError("ZIP 根目录缺少 autojobs.json。")
        metadata = archive.getinfo("autojobs.json")
        if metadata.file_size > 65536:
            raise PackageError("任务声明超过 64 KiB。")
        manifest = PackageManifest.model_validate(json.loads(
            archive.read(metadata).decode("utf-8"), object_pairs_hook=_unique_fields))
        if manifest.entrypoint not in archive.namelist() or manifest.entrypoint.casefold() not in files:
            raise PackageError("声明的入口文件不存在。")
        # 校验每个 CRC，保证上传成功后不会留下到执行时才发现损坏的包。
        for entry in entries:
            if not entry.is_dir():
                with archive.open(entry) as stream:
                    count = 0
                    while chunk := stream.read(65536):
                        count += len(chunk)
                        if count > entry.file_size:
                            raise PackageError("任务包文件大小不一致。")
        return archive, manifest
    except Exception:
        archive.close()
        raise


def validate_package(payload: bytes) -> PackageManifest:
    try:
        archive, manifest = _inspect(payload)
        archive.close()
        return manifest
    except (ValueError, OSError, RuntimeError, zipfile.BadZipFile, NotImplementedError) as exc:
        raise PackageError("任务包无效：请检查入口声明、路径、文件数量与压缩大小。") from exc


def extract_package(payload: bytes, destination: Path) -> PackageManifest:
    """仅解压到调用方新建的空 staging；禁止复用或覆盖任何旧目录。"""
    manifest = validate_package(payload)
    if destination.exists() or any(p.is_symlink() or p.is_junction() for p in destination.parents):
        raise PackageError("解压目录已存在或包含链接。")
    destination.mkdir(parents=True)
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        for entry in archive.infolist():
            target = destination.joinpath(*entry.filename.rstrip("/").split("/"))
            if entry.is_dir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                with archive.open(entry) as source, target.open("xb") as output:
                    while chunk := source.read(65536):
                        output.write(chunk)
    return manifest


def make_script_package(payload: bytes, filename: str) -> bytes:
    try:
        relative_file(filename)
        if "/" in filename or not filename.lower().endswith(".py") or not payload:
            raise ValueError
        payload.decode("utf-8-sig")
        if len(payload) > MAX_PACKAGE_BYTES:
            raise ValueError
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w", compression=zipfile.ZIP_STORED) as archive:
            archive.writestr(filename, payload)
            archive.writestr("autojobs.json", json.dumps({"entrypoint": filename}))
        packaged = stream.getvalue()
        validate_package(packaged)
        return packaged
    except (ValueError, UnicodeError) as exc:
        raise PackageError("单文件上传须为 UTF-8 Python 文件且大小不超过 20 MiB。") from exc


class RunCommand(ProtocolModel):
    run_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")
    task_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")
    version_id: str = Field(pattern=r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")
    operation: Literal["run", "check", "prepare"]
    package_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    manifest: PackageManifest
    python: str = Field(min_length=1, max_length=2048)
    timeout_seconds: float = Field(gt=0, le=31536000, allow_inf_nan=False)
    stop_grace_seconds: float = Field(ge=0, le=300, allow_inf_nan=False)
    queue_deadline_at: str
    parameters: list[TaskParameter] = Field(default_factory=list)

    _parameters = field_validator("parameters")(validate_parameters)

    @field_validator("python")
    @classmethod
    def python_path(cls, value: str) -> str:
        if not PureWindowsPath(value).is_absolute() or re.search(r"[\x00-\x1f]", value):
            raise ValueError("Python 需要 Windows 绝对路径。")
        return value
