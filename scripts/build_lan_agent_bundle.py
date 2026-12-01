"""从明确的运行 wheel 和可选公共 CA 构建执行端；不复制工作区或设备状态。"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import ssl
from pathlib import Path
from urllib.parse import urlsplit
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
TEMPLATES = ROOT / "scripts" / "lan_agent_bundle"
TEMPLATE_FILES = (
    "启动执行端.cmd", "查看状态.cmd", "停止执行端.cmd", "start.ps1", "status.ps1", "stop.ps1",
    "common.ps1", "stop_worker.py", "README.txt", "pairing_dialog.ps1", "pair_from_dialog.py",
)


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def validate_origin(value: str) -> str:
    """独立标准库打包工具与运行端采用同一安全路径边界，不导入业务环境。"""
    if not value or len(value) > 2048 or any(ord(character) <= 32 or ord(character) == 127 for character in value) or "\\" in value or "?" in value or "#" in value:
        raise ValueError("server-url 包含空白或非法字符")
    parsed = urlsplit(value)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username is not None
            or parsed.password is not None or "%" in parsed.hostname
            or not re.fullmatch(r"(?:/[A-Za-z0-9_-]+)*/?", parsed.path)
            or parsed.query or parsed.fragment):
        raise ValueError("server-url 必须是无账号或查询参数的 HTTPS 地址，可包含安全应用路径")
    try:
        port = parsed.port
    except ValueError as exc:
        raise ValueError("server-url 端口无效") from exc
    if port is not None and port < 1:
        raise ValueError("server-url 端口无效")
    host = parsed.hostname
    host = f"[{host}]" if ":" in host else host.encode("idna").decode("ascii")
    return f"https://{host}" + (f":{port}" if port is not None else "") + parsed.path.rstrip("/")


def validate_ca(path: Path) -> bytes:
    if not path.is_file() or path.is_symlink():
        raise ValueError("CA 必须是普通 PEM 文件")
    raw = path.read_bytes()
    if len(raw) > 65536:
        raise ValueError("CA 文件过大")
    try:
        contents = raw.decode("ascii")
    except UnicodeDecodeError as exc:
        raise ValueError("CA 必须是 ASCII PEM 证书") from exc
    if "PRIVATE KEY" in contents or not re.fullmatch(
        r"\s*(?:-----BEGIN CERTIFICATE-----[A-Za-z0-9+/=\r\n]+-----END CERTIFICATE-----\s*)+",
        contents,
    ):
        raise ValueError("只允许公共 PEM 证书，禁止私钥或混合内容")
    try:
        ssl.create_default_context(cadata=contents)
    except ssl.SSLError as exc:
        raise ValueError("CA 证书格式无效") from exc
    return raw


def wheel_distribution(path: Path) -> str:
    if path.is_symlink() or not path.is_file() or not re.fullmatch(r"[A-Za-z0-9_.+-]+\.whl", path.name):
        raise ValueError("wheel 必须是名称有效的普通文件")
    with ZipFile(path) as archive:
        names = archive.namelist()
        metadata = [name for name in names if name.endswith(".dist-info/METADATA")]
        if len(metadata) != 1 or any(
            name.startswith(("/", "\\")) or ".." in name.replace("\\", "/").split("/")
            or any(marker in name.lower() for marker in (".dpapi", "private.key", "credentials.json", ".env"))
            for name in names
        ):
            raise ValueError(f"wheel 内容非法或包含敏感文件：{path.name}")
        content = archive.read(metadata[0]).decode("utf-8")
        match = re.search(r"^Name: ([A-Za-z0-9_.-]+)\r?$", content, re.MULTILINE)
        if match is None:
            raise ValueError(f"wheel 缺少有效发行名称：{path.name}")
        return re.sub(r"[-_.]+", "-", match.group(1)).lower()


def build_bundle(*, wheelhouse: Path, ca_file: Path | None = None, server_url: str, destination: Path,
                 wheels: tuple[Path, ...] = ()) -> tuple[Path, Path]:
    origin = validate_origin(server_url)
    ca = validate_ca(ca_file) if ca_file is not None else None
    if not wheelhouse.is_dir() or wheelhouse.is_symlink():
        raise ValueError("wheelhouse 必须是普通目录")
    sources = sorted((*wheelhouse.glob("*.whl"), *wheels), key=lambda path: path.name)
    if not sources:
        raise ValueError("wheelhouse 不能为空")
    distributions: set[str] = set()
    filenames: set[str] = set()
    for source in sources:
        distribution = wheel_distribution(source)
        if distribution in distributions or source.name.lower() in filenames:
            raise ValueError(f"wheel 发行名称重复：{distribution}")
        distributions.add(distribution)
        filenames.add(source.name.lower())
    if not {"autojobs-agent", "autojobs-protocol"} <= distributions:
        raise ValueError("离线包必须包含 autojobs-agent 与 autojobs-protocol wheel")
    for name in TEMPLATE_FILES:
        if not (TEMPLATES / name).is_file():
            raise ValueError(f"缺少启动器模板：{name}")
    destination = destination.resolve()
    archive_path = destination.with_name(destination.name + ".zip")
    checksum_path = destination.parent / (destination.name + ".SHA256SUMS.txt")
    if any(path.exists() for path in (destination, archive_path, checksum_path)):
        raise ValueError("目标已存在；请使用新的输出目录，不覆盖已安装或已交付的包")
    destination.mkdir(parents=True, exist_ok=False)
    for name in TEMPLATE_FILES:
        shutil.copyfile(TEMPLATES / name, destination / name)
    if ca is not None:
        (destination / "root-ca.pem").write_bytes(ca)
    (destination / "bundle-config.json").write_text(
        json.dumps({"format_version": 1, "server_url": origin,
                    "ca_mode": "custom" if ca is not None else "default"}, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    packaged_wheels = destination / "wheelhouse"
    packaged_wheels.mkdir()
    requirements: list[str] = []
    for source in sources:
        target = packaged_wheels / source.name
        shutil.copyfile(source, target)
        requirements.append(f"./wheelhouse/{source.name} --hash=sha256:{sha256(target)}")
    (destination / "requirements-offline.txt").write_text("\n".join(requirements) + "\n", encoding="ascii")
    checksums = [
        f"{sha256(path)}  {path.relative_to(destination).as_posix()}"
        for path in sorted(destination.rglob("*")) if path.is_file()
    ]
    (destination / "SHA256SUMS.txt").write_text("\n".join(checksums) + "\n", encoding="utf-8")
    with ZipFile(archive_path, "x", compression=ZIP_DEFLATED) as archive:
        for path in sorted(destination.rglob("*")):
            if path.is_file():
                archive.write(path, Path(destination.name) / path.relative_to(destination))
    checksum_path.write_text(f"{sha256(archive_path)}  {archive_path.name}\n", encoding="utf-8")
    return archive_path, checksum_path


def build_update(previous: Path, updated: Path, archive_path: Path) -> Path:
    """只更新启动器与校验清单；CA、地址、运行wheel必须与旧包一致。"""
    previous_wheels = {path.name: sha256(path) for path in (previous / "wheelhouse").glob("*.whl")}
    updated_wheels = {path.name: sha256(path) for path in (updated / "wheelhouse").glob("*.whl")}
    if not previous_wheels or previous_wheels != updated_wheels:
        raise ValueError("运行依赖变化，需要完整新包，不能使用启动器补丁")
    old_ca, new_ca = previous / "root-ca.pem", updated / "root-ca.pem"
    if (old_ca.exists() != new_ca.exists()
            or old_ca.exists() and old_ca.read_bytes() != new_ca.read_bytes()):
        raise ValueError("CA配置变化，需要在新目录部署完整安装包")
    for name in ("bundle-config.json", "requirements-offline.txt"):
        if (previous / name).read_bytes() != (updated / name).read_bytes():
            raise ValueError("中台地址、CA或依赖配置变化，不能覆盖旧安装目录")
    if archive_path.exists():
        raise ValueError("更新包已存在，未覆盖")
    changed = [name for name in TEMPLATE_FILES
               if not (previous / name).is_file()
               or (previous / name).read_bytes() != (updated / name).read_bytes()]
    if not changed:
        raise ValueError("没有需要更新的启动器文件")
    archive_path.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(archive_path, "x", compression=ZIP_DEFLATED) as archive:
        for name in (*changed, "SHA256SUMS.txt"):
            archive.write(updated / name, name)
    return archive_path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--wheelhouse", required=True, type=Path)
    parser.add_argument("--wheel", action="append", type=Path, default=[], help="补充运行 wheel，可重复")
    parser.add_argument("--ca-file", type=Path, help="可选公共CA；省略时使用默认可信证书链")
    parser.add_argument("--server-url", required=True)
    parser.add_argument("--destination", type=Path, default=ROOT / "data/tmp/lan-delivery/AutoJobs-Agent-LAN")
    options = parser.parse_args()
    try:
        archive, checksum = build_bundle(
            wheelhouse=options.wheelhouse, ca_file=options.ca_file, server_url=options.server_url,
            destination=options.destination, wheels=tuple(options.wheel),
        )
    except (OSError, ValueError) as exc:
        parser.exit(2, f"构建失败：{exc}\n")
    print(archive)
    print(checksum)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
