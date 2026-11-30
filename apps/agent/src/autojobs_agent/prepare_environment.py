"""在受控 Job 内创建独立环境；本模块入口只由 Worker 显式启动。"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import venv
from pathlib import Path


def main() -> None:
    configuration = json.loads(Path(os.environ["AUTOJOBS_PREPARE_CONFIG"]).read_text(encoding="utf-8"))
    destination = Path(configuration["destination"])
    if configuration.get("reuse"):
        if not (destination / "pyvenv.cfg").is_file():
            raise RuntimeError("已登记目录不是虚拟环境，拒绝安装。")
    else:
        # 归属由 Worker 验证；允许修复上轮中断留下的本任务目录，不清空目录。
        venv.EnvBuilder(with_pip=True, clear=False).create(destination)
    python = destination / "Scripts" / "python.exe"
    requirements = configuration["requirements"]
    if requirements:
        subprocess.run([str(python), "-m", "pip", "--isolated", "install", "--disable-pip-version-check",
                        "--no-input", "--retries", "2", "--timeout", "30", *requirements],
                       check=True, timeout=1500)
    # 成功标志仅表示安装完成；Worker 仍须按本轮冻结清单复检。
    Path(os.environ["AUTOJOBS_PREPARE_OUTPUT"]).write_text(
        json.dumps({"python": str(python)}), encoding="utf-8")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        print(f"环境准备失败（{type(error).__name__}）；共享环境可能已有部分变更，请复检。", file=sys.stderr)
        raise SystemExit(1) from None
