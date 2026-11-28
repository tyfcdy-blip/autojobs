"""生成百度关键词截图任务包；仅复制明确源码，不运行任务或读取用户Excel。"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

from scripts.build_lan_examples import DEPENDENCIES

ROOT = Path(__file__).resolve().parents[1]


def build_package(destination: Path) -> Path:
    sources = {
        name: ROOT / "examples/baidu_keywords" / name
        for name in ("main.py", "baidu_browser.py", "task_files.py", "README.md")
    }
    sources.update(
        {
            name: ROOT / "examples/lan" / name
            for name in ("browser_support.py", "example_support.py")
        }
    )
    sources["script_sdk.py"] = ROOT / "apps/agent/src/autojobs_agent/script_sdk.py"
    for source in sources.values():
        if not source.is_file() or source.is_symlink():
            raise ValueError("打包来源缺失或不是普通文件。")
    destination.mkdir(parents=True, exist_ok=False)
    target = destination / "06_baidu_keywords.zip"
    manifest = {
        "protocol_version": "0.1",
        "entrypoint": "main.py",
        "requirements": DEPENDENCIES["browser"] + DEPENDENCIES["excel"],
        "required_files": [name for name in sources if name.endswith(".py") and name != "main.py"],
    }
    with ZipFile(target, "x", compression=ZIP_DEFLATED) as archive:
        archive.writestr("autojobs.json", json.dumps(manifest, ensure_ascii=False, indent=2))
        for name, source in sources.items():
            archive.write(source, name)
    (destination / "README.md").write_bytes(sources["README.md"].read_bytes())
    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    (destination / "SHA256SUMS.txt").write_text(
        f"{digest}  {target.name}\n", encoding="ascii", newline="\n"
    )
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destination", type=Path, required=True)
    print(build_package(parser.parse_args().destination))
