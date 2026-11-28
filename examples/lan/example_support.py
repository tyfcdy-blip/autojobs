"""演示任务的结果边界；实际业务操作由各入口实现。"""

from __future__ import annotations

import logging
import os
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

from script_sdk import cancellation_requested, write_result

logger = logging.getLogger(__name__)


def check_cancelled() -> None:
    if cancellation_requested():
        raise RuntimeError("本轮演示已收到停止请求。")


def output_directory() -> Path:
    run_id = os.environ.get("AUTOJOBS_RUN_ID", "")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", run_id):
        raise ValueError("缺少有效的本轮运行标识。")
    destination = Path(__file__).resolve().parent / "outputs" / run_id
    destination.mkdir(parents=True, exist_ok=False)
    return destination


def run_example(title: str, operation: Callable[[], dict[str, Any]]) -> int:
    try:
        print(f"{title}：开始执行。", flush=True)
        check_cancelled()
        result = operation()
        check_cancelled()
        write_result("success", f"{title}完成，请在执行电脑按返回路径查看产物。", result)
        print(f"{title}：完成，结果已写入中台约定的结果文件。", flush=True)
        return 0
    except Exception as exc:
        logger.exception("%s：执行失败。", title)
        write_result(
            "failed", f"{title}失败：{str(exc)[:1000]}",
            error={"code": "LAN_DEMO_FAILED", "type": type(exc).__name__},
        )
        return 1
