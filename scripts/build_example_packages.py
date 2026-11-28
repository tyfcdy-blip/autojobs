"""把真实 SDK 与隔离示例打包；不创建任务、不接入外部系统。"""

from __future__ import annotations

import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]


def build_packages(destination: Path) -> list[Path]:
    destination.mkdir(parents=True, exist_ok=True)
    examples = ROOT / "examples/platform"
    sdk = ROOT / "apps/agent/src/autojobs_agent/script_sdk.py"
    packages: list[Path] = []
    for script in ("summary", "failure", "long_running"):
        target = destination / f"{script}.zip"
        manifest = {
            "protocol_version": "0.1", "entrypoint": "main.py", "requirements": [],
            "required_files": ["sample.csv"] if script == "summary" else [],
        }
        with ZipFile(target, "w", compression=ZIP_DEFLATED) as archive:
            archive.writestr("autojobs.json", json.dumps(manifest, ensure_ascii=False))
            archive.write(examples / f"{script}.py", "main.py")
            archive.write(sdk, "script_sdk.py")
            if script == "summary":
                archive.write(examples / "sample.csv", "sample.csv")
        packages.append(target)
    return packages


if __name__ == "__main__":
    for package in build_packages(ROOT / "data/tmp/example-packages"):
        print(package)
