"""在新目录创建可运行的业务脚本模板；不配置MCP、不联网、不覆盖已有目录。"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from build_task import SKILL, plain_path, read_file, sdk_path


def initialize(destination: Path) -> dict[str, object]:
    destination = plain_path(destination)
    if destination.exists() or not destination.parent.is_dir():
        raise ValueError("输出须为新目录，且父目录须已存在。")
    template = SKILL / "assets/task-template"
    # 在创建目录前验证全部来源，避免SDK缺失时留下看似可运行的脚手架。
    contents = {name: read_file(template / name) for name in
                ("autojobs.json", "main.py", "test_task.py")}
    contents["script_sdk.py"] = read_file(sdk_path())
    destination.mkdir(exist_ok=False)
    for name, payload in contents.items():
        with (destination / name).open("xb") as output:
            output.write(payload)
    return {"directory": str(destination), "files": sorted(contents),
            "next_step": "先运行模板测试，再替换业务逻辑并更新对应测试；部署前显式打包。"}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        print(json.dumps(initialize(args.output), ensure_ascii=False))
    except (OSError, ValueError):
        parser.exit(1, "初始化未完成，请检查完整Skill、已有父目录及新输出目录。"
                    "已有目录不会覆盖；若磁盘写入中断，请检查本次留下的文件。\n")


if __name__ == "__main__":
    main()
