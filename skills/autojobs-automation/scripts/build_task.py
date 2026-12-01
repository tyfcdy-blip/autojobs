"""按显式清单打包，不执行代码；业务声明最终由中台共享协议验证。"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import stat
import zipfile
from pathlib import Path, PureWindowsPath

MAX_BYTES = 20 * 1024 * 1024
SKILL = Path(__file__).resolve().parents[1]


def plain_path(path: Path) -> Path:
    candidate = path.absolute()
    for part in (candidate, *candidate.parents):
        if part.is_symlink() or part.is_junction():
            raise ValueError("路径不能包含链接或联接点。")
        if part.exists() and getattr(part.lstat(), "st_file_attributes", 0) & 0x400:
            raise ValueError("路径不能包含重解析点。")
    return candidate


def relative_name(name: str) -> str:
    parts = name.split("/")
    if (not name or len(name) > 240 or "\\" in name or PureWindowsPath(name).drive
            or any(part in ("", ".", "..") for part in parts)):
        raise ValueError("文件清单必须为规范相对路径。")
    if any(part.endswith((" ", ".")) or PureWindowsPath(part).is_reserved()
           or re.search(r'[<>:"|?*\x00-\x1f]', part) for part in parts):
        raise ValueError("文件名称不适用于 Windows 执行电脑。")
    if any(part.casefold().startswith(".env") or part.casefold() in
           {".git", ".venv", "node_modules", "credentials.json", "config.private.json"}
           for part in parts) or Path(name).suffix.lower() in {".pem", ".key", ".pfx", ".p12"}:
        raise ValueError("不允许打包凭据或本地环境配置。")
    return name


def read_file(path: Path, limit: int = MAX_BYTES) -> bytes:
    source = plain_path(path)
    if not source.is_file() or source.stat().st_size > limit:
        raise ValueError("文件不存在、不是普通文件或超出大小限制。")
    with source.open("rb") as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise ValueError("只允许普通文件。")
        payload = stream.read(limit + 1)
    if len(payload) > limit:
        raise ValueError("文件超出大小限制。")
    return payload


def sdk_path() -> Path:
    distributed = SKILL / "assets/script_sdk.py"
    if distributed.is_file():
        return distributed
    repository = SKILL.parents[1] / "apps/agent/src/autojobs_agent/script_sdk.py"
    if repository.is_file():
        return repository
    raise ValueError("分发包缺少脚本 SDK，请重新获取完整 Skill 包。")


def build(source: Path, names: list[str], output: Path) -> dict[str, object]:
    source = plain_path(source)
    output = plain_path(output)
    if not source.is_dir() or not output.parent.is_dir() or output.exists():
        raise ValueError("源目录和输出父目录须存在，输出文件须为新文件。")
    if output.suffix.lower() != ".zip" or len(output.name) > 200 or not names or len(names) > 998:
        raise ValueError("必须指定业务文件，输出为 ZIP，文件总数最多1000。")
    files: dict[str, bytes] = {"autojobs.json": read_file(source / "autojobs.json", 65536),
                               "script_sdk.py": read_file(sdk_path())}
    seen = {name.casefold() for name in files}
    for raw_name in names:
        name = relative_name(raw_name)
        if name.casefold() in seen:
            raise ValueError("文件清单重复或与内置文件重名。")
        seen.add(name.casefold())
        files[name] = read_file(source.joinpath(*name.split("/")))
        if sum(map(len, files.values())) > MAX_BYTES:
            raise ValueError("任务包内容超过20 MiB。")
    manifest = json.loads(files["autojobs.json"].decode("utf-8"))
    if not isinstance(manifest, dict) or manifest.get("entrypoint") not in files:
        raise ValueError("autojobs.json 的入口必须在显式文件清单中。")
    buffer = io.BytesIO()
    # 不压缩使限额确定，避免高压缩比导致合法的重复文本被服务端拒绝。
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_STORED) as archive:
        for name, payload in sorted(files.items()):
            entry = zipfile.ZipInfo(name, (2026, 1, 1, 0, 0, 0))
            entry.external_attr = (stat.S_IFREG | 0o644) << 16
            archive.writestr(entry, payload)
    payload = buffer.getvalue()
    if len(payload) > MAX_BYTES:
        raise ValueError("任务包超过20 MiB。")
    with output.open("xb") as target:
        target.write(payload)
    return {"file": str(output), "sha256": hashlib.sha256(payload).hexdigest(),
            "size_bytes": len(payload), "files": sorted(files)}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", required=True, type=Path)
    parser.add_argument("--file", action="append", required=True, dest="files")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(build(args.source, args.files, args.output), ensure_ascii=False))
    except (OSError, ValueError) as error:
        print(json.dumps({"error": type(error).__name__, "message": "打包失败，请检查文件清单、声明与路径。"},
                         ensure_ascii=False))
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
