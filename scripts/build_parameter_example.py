"""构建不含业务数据和秘密的参数接入示例。"""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]


def build_example(destination: Path) -> Path:
    destination.mkdir(parents=True, exist_ok=True)
    target = destination / "05_parameter_csv_merge.zip"
    with ZipFile(target, "x", compression=ZIP_DEFLATED) as archive:
        archive.writestr("autojobs.json", json.dumps({
            "protocol_version": "0.1", "entrypoint": "main.py",
            "requirements": [], "required_files": ["script_sdk.py"],
        }))
        archive.write(ROOT / "examples/parameters/merge_csv.py", "main.py")
        archive.write(ROOT / "apps/agent/src/autojobs_agent/script_sdk.py", "script_sdk.py")
        archive.write(ROOT / "examples/parameters/README.md", "README.md")
    for number, rows in enumerate(((('演示甲', 12), ('演示乙', 8)),
                                   (('演示丙', 5), ('演示丁', 10))), start=1):
        with (destination / f"part-{number}.csv").open("x", encoding="utf-8-sig", newline="") as stream:
            writer = csv.writer(stream)
            writer.writerow(["名称", "数量"])
            writer.writerows(rows)
    (destination / "README.md").write_bytes((ROOT / "examples/parameters/README.md").read_bytes())
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--destination", required=True, type=Path)
    print(build_example(parser.parse_args().destination))
