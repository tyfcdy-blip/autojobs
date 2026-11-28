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
    if destination.exists():
        raise RuntimeError("准备目录已存在，拒绝覆盖。")
    venv.EnvBuilder(with_pip=True, clear=False).create(destination)
    python = destination / "Scripts" / "python.exe"
    requirements = configuration["requirements"]
    if requirements:
        subprocess.run([str(python), "-m", "pip", "--isolated", "install", "--disable-pip-version-check",
                        "--no-input", "--retries", "2", "--timeout", "30", *requirements],
                       check=True, timeout=1500)
    # 成功标志仅表示安装完成；Worker 还须用新解释器复检才能切换环境。
    Path(os.environ["AUTOJOBS_PREPARE_OUTPUT"]).write_text(
        json.dumps({"python": str(python)}), encoding="utf-8")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        print(f"环境准备失败（{type(error).__name__}）；原有解释器和任务环境未修改。", file=sys.stderr)
        raise SystemExit(1) from None
