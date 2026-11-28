"""服务器安装的进程、文件和离线产物边界；仅使用 Python 标准库。"""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
import subprocess
import tarfile
import tempfile
from pathlib import Path, PurePosixPath
from typing import Optional


class InstallError(ValueError):
    """可安全显示给安装人员的错误。"""


def run(
    arguments: list[str],
    *,
    input_text: Optional[str] = None,
    env: Optional[dict[str, str]] = None,
    timeout: int = 120,
) -> str:
    process_env = {
        key: value
        for key, value in os.environ.items()
        if not key.startswith(("AUTOJOBS_", "COMPOSE_"))
        and key
        not in (
            "DOCKER_HOST",
            "DOCKER_CONTEXT",
            "DOCKER_TLS_VERIFY",
            "DOCKER_CERT_PATH",
        )
    }
    process_env.update(env or {})
    if arguments and arguments[0] == "docker":
        # 显式固定本机socket，不能被当前context或环境覆盖为另一台生产服务器。
        arguments = ["docker", "--host=unix:///var/run/docker.sock", *arguments[1:]]
    try:
        result = subprocess.run(
            arguments,
            input=input_text,
            text=True,
            encoding="utf-8",
            capture_output=True,
            timeout=timeout,
            env=process_env,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise InstallError(
            "外部命令不可用或超时；保留现场，请检查 Docker 状态后重试。"
        ) from exc
    if result.returncode:
        # psql/Compose 的原始响应可能包含密码或展开后的配置，不能原样回显。
        raise InstallError(
            f"{arguments[0]} 操作失败（退出码 {result.returncode}）；未显示敏感原始输出。"
        )
    return result.stdout


def plain_path(path: Path) -> Path:
    path = path.absolute()
    for entry in (path, *path.parents):
        if entry.is_symlink() or (
            entry.exists() and getattr(entry.lstat(), "st_file_attributes", 0) & 0x400
        ):
            raise InstallError("安装路径不能包含符号链接或重解析点。")
    return path


def digest(path: Path) -> str:
    plain_path(path)
    checksum = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            checksum.update(chunk)
    return checksum.hexdigest()


def atomic_write(path: Path, content: bytes, mode: int = 0o600) -> None:
    plain_path(path)
    original = path.stat() if path.exists() else None
    descriptor, name = tempfile.mkstemp(prefix=".autojobs-write-", dir=path.parent)
    pending = Path(name)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            if hasattr(os, "fchmod"):
                os.fchmod(stream.fileno(), mode)
            else:
                os.chmod(pending, mode)
            if original is not None and hasattr(os, "fchown"):
                os.fchown(stream.fileno(), original.st_uid, original.st_gid)
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(pending, path)
    finally:
        pending.unlink(missing_ok=True)


def private_json(path: Path, content: dict) -> None:
    atomic_write(
        path, (json.dumps(content, ensure_ascii=False, indent=2) + "\n").encode()
    )


def verify_bundle(folder: Path) -> dict:
    plain_path(folder)
    manifest_path = plain_path(folder / "manifest.json")
    manifest = json.loads(manifest_path.read_text("utf-8"))
    if not isinstance(manifest, dict):
        raise InstallError("部署包清单必须是对象。")
    files = manifest.get("files", {})
    required = {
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
    }
    if (
        not isinstance(files, dict)
        or manifest.get("format_version") != 1
        or not required <= files.keys()
        or len(files) > 10050
    ):
        raise InstallError("部署包清单缺失或版本不受支持，请使用带安装脚本的新包。")
    for relative, record in files.items():
        if not isinstance(record, dict) or not isinstance(relative, str):
            raise InstallError("部署包文件校验字段无效。")
        name = PurePosixPath(relative)
        if (
            name.is_absolute()
            or ".." in name.parts
            or "\\" in relative
            or str(name) != relative
        ):
            raise InstallError("部署包清单含非法路径。")
        path = plain_path(folder / relative)
        if not path.is_file() or not stat.S_ISREG(path.stat().st_mode):
            raise InstallError("部署包文件缺失或不是普通文件。")
        if path.stat().st_size != record.get("size") or digest(path) != record.get(
            "sha256"
        ):
            raise InstallError("部署包内容与校验清单不一致，请重新上传完整发布包。")
    image = manifest.get("image", {})
    if image.get("platform") != "linux/amd64" or not re.fullmatch(
        r"[a-zA-Z0-9][a-zA-Z0-9._:/-]{0,254}", image.get("tag", "")
    ):
        raise InstallError("镜像平台或标签无效。")
    if ":" not in image["tag"].rsplit("/", 1)[-1]:
        raise InstallError("镜像必须使用明确版本标签。")
    return manifest


def verify_loaded_image(folder: Path, tag: str) -> None:
    """经典与containerd镜像存储的.Id不同，核对实际配置和层内容。"""
    with tarfile.open(folder / "server-image.tar", "r") as archive:
        manifest_stream = archive.extractfile("manifest.json")
        if manifest_stream is None:
            raise InstallError("镜像归档的manifest不是普通文件。")
        with manifest_stream:
            entries = json.load(manifest_stream)
        candidates = [
            entry for entry in entries if tag in (entry.get("RepoTags") or [])
        ]
        if len(candidates) != 1:
            raise InstallError("镜像归档的标签不唯一。")
        config_stream = archive.extractfile(candidates[0]["Config"])
        if config_stream is None:
            raise InstallError("镜像归档的配置不是普通文件。")
        with config_stream:
            expected = json.load(config_stream)
    actual = json.loads(run(["docker", "image", "inspect", tag]))[0]
    if actual.get("Os") != "linux" or actual.get("Architecture") != "amd64":
        raise InstallError("导入的镜像平台不匹配。")
    if actual.get("RootFS", {}).get("Layers") != expected.get("rootfs", {}).get(
        "diff_ids"
    ):
        raise InstallError("导入的镜像层与交付包不匹配。")
    keys = (
        "User",
        "Env",
        "Entrypoint",
        "Cmd",
        "WorkingDir",
        "Labels",
        "Volumes",
        "ExposedPorts",
        "StopSignal",
        "Healthcheck",
        "OnBuild",
        "Shell",
        "ArgsEscaped",
    )
    if any(
        actual.get("Config", {}).get(key) != expected.get("config", {}).get(key)
        for key in keys
    ):
        raise InstallError("导入的镜像启动配置与交付包不匹配。")


def mapped_path(
    container_path: str, mounts: list, *, directory_mount: bool = False
) -> Path:
    location = PurePosixPath(container_path)
    for mount in sorted(
        mounts, key=lambda item: len(item["Destination"]), reverse=True
    ):
        base = PurePosixPath(mount["Destination"])
        if location == base or base in location.parents:
            if mount["Type"] != "bind":
                raise InstallError(
                    "Nginx配置与网页需使用宿主bind挂载；当前方式请使用手工部署说明。"
                )
            if directory_mount and not Path(mount["Source"]).is_dir():
                raise InstallError(
                    "待修改的站点必须位于目录bind挂载内；单文件挂载无法安全原子替换，请按手工说明接入。"
                )
            return plain_path(Path(mount["Source"]) / str(location.relative_to(base)))
    raise InstallError("Nginx目标文件没有对应的宿主挂载，未修改任何站点配置。")
