"""只记录连接诊断白名单字段；最多保留当前与上一份各 128 KiB 日志。"""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from autojobs_agent.contracts import require_plain_path
from autojobs_agent.windows.files import snapshot_lock

HISTORY_FILE = "connection-history.jsonl"
MAX_HISTORY_BYTES = 128 * 1024


def utc_timestamp(instant: float | None) -> str | None:
    return datetime.fromtimestamp(instant, UTC).isoformat() if instant is not None else None


def append_connection_event(
    state_dir: Path,
    *,
    occurred_at: float,
    stage: Literal["startup", "heartbeat", "local_snapshot"],
    event: Literal["failed", "recovered", "connected", "stopped"],
    code: str | None = None,
    exception_type: str | None = None,
    consecutive_failures: int = 0,
    first_failure_at: float | None = None,
    last_success_at: float | None = None,
) -> None:
    if stage not in {"startup", "heartbeat", "local_snapshot"} or event not in {
        "failed", "recovered", "connected", "stopped",
    }:
        raise ValueError("连接诊断事件类型无效。")
    if code is not None and re.fullmatch(r"[A-Z][A-Z_]{0,63}", code) is None:
        raise ValueError("连接诊断只接受固定错误代码。")
    if exception_type is not None and re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,63}", exception_type) is None:
        raise ValueError("连接诊断异常类型无效。")
    if type(consecutive_failures) is not int or consecutive_failures < 0:
        raise ValueError("连接诊断失败次数无效。")
    payload = (json.dumps({
        "occurred_at": utc_timestamp(occurred_at), "channel": "heartbeat", "stage": stage,
        "event": event, "error_code": code, "exception_type": exception_type,
        "consecutive_failures": consecutive_failures,
        "first_failure_at": utc_timestamp(first_failure_at),
        "last_success_at": utc_timestamp(last_success_at),
    }, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
    if len(payload) > MAX_HISTORY_BYTES:
        raise ValueError("连接诊断事件超出上限。")
    path = require_plain_path(state_dir / HISTORY_FILE)
    with snapshot_lock(path):
        path = require_plain_path(path)
        if path.exists() and path.stat().st_size + len(payload) > MAX_HISTORY_BYTES:
            previous = require_plain_path(path.with_suffix(".jsonl.1"))
            path.replace(previous)
        with path.open("ab") as stream:
            stream.write(payload)
