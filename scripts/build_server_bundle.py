"""从已构建镜像和前端静态产物生成离线服务器包；不构建、不部署、不读取本机秘密。"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
DEPLOY_FILES = (
    "compose.shared.yml",
    ".env.shared.example",
    "nginx.shared.conf.template",
    "SHARED_DEPLOY.md",
    "install.sh",
    "install_server.py",
    "install_support.py",
    "install_runtime.py",
    "install_nginx.py",
    "install_database.py",
    "install-container.sh",
    "install_container.py",
    "upgrade.sh",
    "upgrade_server.py",
    "upgrade_support.py",
    "upgrade_probe.py",
    "upgrade_nginx.py",
    "upgrade_site.py",
    "UPGRADE.md",
)
STATIC_EXTENSIONS = frozenset(
    {
        ".html",
        ".css",
        ".js",
        ".mjs",
        ".svg",
        ".png",
        ".jpg",
        ".jpeg",
        ".gif",
        ".webp",
        ".avif",
        ".ico",
        ".woff",
        ".woff2",
        ".ttf",
        ".otf",
        ".wasm",
        ".webmanifest",
    }
)
IMAGE_FORMAT = (
    '{"id":{{json .Id}},"os":{{json .Os}},'
    '"architecture":{{json .Architecture}},"tags":{{json .RepoTags}}}'
)


def digest(path: Path) -> str:
    checksum = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            checksum.update(chunk)
    return checksum.hexdigest()


def plain_path(path: Path, *, directory: bool) -> Path:
    """先检查路径及祖先，再解析，避免符号链接或 Windows junction 隐藏来源。"""
    absolute = path.absolute()
    for entry in (absolute, *absolute.parents):
        metadata = entry.lstat()
        if (
            stat.S_ISLNK(metadata.st_mode)
            or getattr(metadata, "st_file_attributes", 0) & 0x400
        ):
            raise ValueError("输入或输出路径包含符号链接、重解析点")
    if not (absolute.is_dir() if directory else absolute.is_file()):
        raise ValueError("需要普通目录" if directory else "需要普通文件")
    return absolute.resolve(strict=True)


def frontend_files(frontend: Path) -> tuple[Path, list[Path]]:
    root = plain_path(frontend, directory=True)
    published = plain_path(ROOT / "apps/frontend/public/documents", directory=True)
    catalog_path = plain_path(published / "catalog.json", directory=False)
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    registered = {"documents/catalog.json": catalog_path}
    for entry in catalog["items"]:
        filename = entry["filename"]
        if not isinstance(filename, str) or not re.fullmatch(
            r"[A-Za-z0-9][A-Za-z0-9._-]*\.(?:md|py|txt|zip)", filename
        ) or "documents/" + filename in registered:
            raise ValueError("文档目录包含非法或重复文件名")
        source = plain_path(published / filename, directory=False)
        if source.stat().st_size != entry["size_bytes"] or digest(source) != entry["sha256"]:
            raise ValueError("公开文档与目录摘要不一致，请重新生成")
        registered["documents/" + filename] = source
    included_documents: set[str] = set()
    files: list[Path] = []
    total = 0
    for current, directories, filenames in os.walk(root, followlinks=False):
        for name in directories:
            plain_path(Path(current) / name, directory=True)
            if name.startswith("."):
                raise ValueError("前端产物包含隐藏目录，未打包")
        for name in filenames:
            source = plain_path(Path(current) / name, directory=False)
            relative = source.relative_to(root).as_posix()
            if relative.startswith("documents/"):
                if relative not in registered or digest(source) != digest(registered[relative]):
                    raise ValueError("前端包含未登记或与发布源不一致的文档")
                included_documents.add(relative)
            if (
                not source.is_relative_to(root)
                or name.startswith(".")
                or (relative not in registered and source.suffix.lower() not in STATIC_EXTENSIONS)
                or re.search(
                    r"credential|secret|password|registration|private[._-]?key|\.env",
                    name,
                    re.IGNORECASE,
                )
            ):
                raise ValueError("前端产物包含非静态或敏感文件，未打包")
            total += source.stat().st_size
            files.append(source)
            if len(files) > 10000 or total > 1024 * 1024 * 1024:
                raise ValueError("前端产物超过 10000 文件或 1 GiB 限制")
    if root / "index.html" not in files:
        raise ValueError("前端目录缺少 index.html；请先构建前端")
    if included_documents != set(registered):
        raise ValueError("前端缺少文档中心资料，请重新生成并构建")
    return root, sorted(files)


def reject_private_key(path: Path) -> None:
    tail = b""
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            combined = tail + chunk
            if re.search(rb"-----BEGIN [A-Z ]*PRIVATE KEY-----", combined):
                raise ValueError("打包输入含私钥标记，未交付")
            tail = combined[-128:]


def run_command(arguments: list[str], *, timeout: int = 60) -> str:
    try:
        completed = subprocess.run(
            arguments,
            cwd=ROOT,
            capture_output=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ValueError(f"{arguments[0]} 命令不可用或执行超时") from exc
    if completed.returncode:
        # Docker/Git 的原始输出可能包含本机路径和配置，不直接进入交付日志。
        raise ValueError(f"{arguments[0]} 命令失败，退出码 {completed.returncode}")
    return completed.stdout


def image_metadata(image: str) -> dict[str, Any]:
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,254}", image):
        raise ValueError("镜像名称格式无效")
    if ":" not in image.rsplit("/", 1)[-1]:
        raise ValueError("需要显式镜像标签，不能依赖默认 latest")
    try:
        metadata = json.loads(
            run_command(["docker", "image", "inspect", image, "--format", IMAGE_FORMAT])
        )
    except json.JSONDecodeError as exc:
        raise ValueError("Docker 镜像元数据格式无效") from exc
    if (
        not isinstance(metadata, dict)
        or metadata.get("os") != "linux"
        or metadata.get("architecture") != "amd64"
        or not isinstance(metadata.get("id"), str)
        or not re.fullmatch(r"sha256:[a-f0-9]{64}", metadata["id"])
        or not isinstance(metadata.get("tags"), list)
        or image not in metadata["tags"]
    ):
        raise ValueError("需要带指定标签的 Linux amd64 本地镜像")
    return {"tag": image, "id": metadata["id"], "platform": "linux/amd64"}


def source_metadata() -> dict[str, Any]:
    commit = run_command(["git", "rev-parse", "HEAD"]).strip()
    if not re.fullmatch(r"[a-f0-9]{40,64}", commit):
        raise ValueError("无法确认当前 Git 基准")
    dirty = bool(
        run_command(
            ["git", "status", "--porcelain", "--untracked-files=normal"]
        ).strip()
    )
    return {
        "base_commit": commit,
        "working_tree_dirty": dirty,
        "basis": "当前已构建产物；基准提交不代表未提交改动已入库",
    }


def write_archive(payload: Path, archive: Path, *, modified_at: int) -> None:
    def normalize(member: tarfile.TarInfo) -> tarfile.TarInfo:
        member.uid = member.gid = 0
        member.uname = member.gname = ""
        # 使用与发布清单一致的创建时间，避免旧版tar把Unix纪元报告为异常时间。
        member.mtime = modified_at
        member.mode = 0o755 if member.isdir() else 0o644
        return member

    with (
        archive.open("xb") as raw,
        gzip.GzipFile(
            fileobj=raw, mode="wb", filename="", compresslevel=1, mtime=0
        ) as zipped,
        tarfile.open(fileobj=zipped, mode="w|") as tar,
    ):
        for entry in (payload, *sorted(payload.rglob("*"))):
            relative = Path(payload.name) / entry.relative_to(payload)
            tar.add(
                entry, arcname=relative.as_posix(), recursive=False, filter=normalize
            )


def build_bundle(*, output: Path, image: str, frontend_dir: Path) -> tuple[Path, Path]:
    output = output.absolute()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}", output.name):
        raise ValueError("输出目录名限英文字母、数字、点、下划线和连字符")
    # 使用现有普通父目录，避免自动创建到错误挂载点；三个交付目标都拒绝覆盖。
    parent = plain_path(output.parent, directory=True)
    output = parent / output.name
    archive = parent / f"{output.name}.tar.gz"
    checksum = parent / f"{output.name}.SHA256SUMS.txt"
    if any(os.path.lexists(path) for path in (output, archive, checksum)):
        raise ValueError("交付目标已存在，请使用新的输出目录")
    frontend, static_files = frontend_files(frontend_dir)
    if output.is_relative_to(frontend):
        raise ValueError("输出目录不能位于前端输入目录内")
    templates = [
        plain_path(ROOT / "config/deploy" / name, directory=False)
        for name in DEPLOY_FILES
    ]
    # dist和public即使同时过时也不能发布；用同一生成器校验当前维护源。
    run_command([sys.executable, str(ROOT / "scripts/build_document_center.py"), "--check"], timeout=60)
    metadata = image_metadata(image)
    source = source_metadata()

    # 临时目录位于已校验的父目录内，清理仅由 TemporaryDirectory 管理自己的目录。
    with tempfile.TemporaryDirectory(
        prefix=".autojobs-server-", dir=parent
    ) as temporary:
        staging = Path(temporary)
        payload = staging / output.name
        payload.mkdir()
        for template in templates:
            reject_private_key(template)
            shutil.copyfile(template, payload / template.name)
        for original in static_files:
            # 在复制前再次检查，普通工作区文件发生变化时不跨链接读取。
            plain_path(original, directory=False)
            reject_private_key(original)
            target = payload / "frontend" / original.relative_to(frontend)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(original, target)
        image_archive = payload / "server-image.tar"
        run_command(
            ["docker", "image", "save", "--output", str(image_archive), image],
            timeout=600,
        )
        if not image_archive.is_file() or image_archive.stat().st_size == 0:
            raise ValueError("Docker 未生成有效镜像归档")
        if image_metadata(image) != metadata:
            raise ValueError("打包期间镜像标签发生变化，未交付")
        files = {
            path.relative_to(payload).as_posix(): {
                "sha256": digest(path),
                "size": path.stat().st_size,
            }
            for path in sorted(payload.rglob("*"))
            if path.is_file()
        }
        created_at = datetime.now(UTC)
        manifest = {
            "format_version": 1,
            "created_at": created_at.isoformat(),
            "image": metadata,
            "source": source,
            "files": files,
            "checksum_scope": "files 包含所有负载文件；manifest.json 自身由外层归档校验覆盖",
        }
        (payload / "manifest.json").write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        pending_archive = staging / archive.name
        write_archive(payload, pending_archive, modified_at=int(created_at.timestamp()))
        pending_checksum = staging / checksum.name
        pending_checksum.write_text(
            f"{digest(pending_archive)}  {archive.name}\n",
            encoding="utf-8",
            newline="\n",
        )
        # 创建目标目录占位，随后只写本轮占有的目录；同名交付绝不合并。
        output.mkdir(exist_ok=False)
        try:
            for entry in payload.iterdir():
                entry.rename(output / entry.name)
            # 硬链接提供独占发布，跨平台均不会覆盖已存在的同名文件。
            os.link(pending_archive, archive)
            try:
                os.link(pending_checksum, checksum)
            except OSError:
                archive.unlink()
                raise
        except OSError:
            # 只清理本调用独占创建、且父路径已核验的交付目录。
            if output.parent == parent and output.is_dir() and not output.is_symlink():
                shutil.rmtree(output)
            raise
    return archive, checksum


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output", type=Path, required=True, help="已存在父目录内的全新交付目录"
    )
    parser.add_argument(
        "--image", required=True, help="已构建的本地 Linux amd64 后端镜像标签"
    )
    parser.add_argument(
        "--frontend-dir", type=Path, required=True, help="已经构建的前端 dist 目录"
    )
    options = parser.parse_args()
    try:
        archive, checksum = build_bundle(
            output=options.output,
            image=options.image,
            frontend_dir=options.frontend_dir,
        )
    except (OSError, ValueError) as exc:
        parser.exit(2, f"构建失败：{exc}\n")
    print(archive)
    print(checksum)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
