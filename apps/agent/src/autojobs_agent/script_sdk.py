"""仅使用标准库的结果写入工具，可直接复制到业务脚本目录使用。"""

from __future__ import annotations

import json
import math
import os
import re
import tempfile
from pathlib import Path
from typing import Any, Literal


def _parameter_fields(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    parameters: dict[str, Any] = {}
    for name, value in pairs:
        if name in parameters:
            raise ValueError("本轮参数包含重复名称。")
        parameters[name] = value
    return parameters


def get_parameters() -> dict[str, str | int | float | bool]:
    """读取本轮冻结参数；旧执行端或直接运行脚本未传参数时返回空字典。"""
    target_text = os.environ.get("AUTOJOBS_PARAMETERS_PATH")
    if target_text is None:
        return {}
    target = Path(target_text)
    if not target_text or not target.is_absolute():
        raise ValueError("缺少有效的本轮参数文件路径。")
    for component in (target, *target.parents):
        if component.is_symlink() or component.is_junction():
            raise ValueError("本轮参数文件不能经过链接目录。")
        if getattr(component.lstat(), "st_file_attributes", 0) & 0x400:
            raise ValueError("本轮参数文件不能经过重解析点。")
    with target.open("rb") as source:
        contents = source.read(32 * 1024 + 1)
    if len(contents) > 32 * 1024:
        raise ValueError("本轮参数超过 32 KiB。")
    try:
        parameters = json.loads(contents.decode("utf-8"), object_pairs_hook=_parameter_fields)
        if not isinstance(parameters, dict) or len(parameters) > 64:
            raise ValueError
        for name, value in parameters.items():
            if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,63}", name) is None:
                raise ValueError
            if type(value) not in (str, int, float, bool):
                raise ValueError
            if isinstance(value, str):
                if len(value) > 2048:
                    raise ValueError
                value.encode("utf-8")
            elif type(value) in (int, float) and not math.isfinite(value):
                raise ValueError
            elif type(value) in (int, float) and int(value) == value and abs(value) > 2**53 - 1:
                raise ValueError
        return parameters
    except (ValueError, UnicodeError, OverflowError, RecursionError) as exc:
        raise ValueError("本轮参数文件内容无效。") from exc


def cancellation_requested() -> bool:
    """脚本自行检查取消标记，并在返回前清理其拥有的资源。"""
    marker = os.environ.get("AUTOJOBS_CANCEL_PATH")
    return bool(marker and Path(marker).is_file())


def write_result(
    status: Literal["success", "failed"],
    message: str,
    result: Any = None,
    *,
    error: dict[str, Any] | None = None,
) -> None:
    run_id = os.environ.get("AUTOJOBS_RUN_ID", "")
    target_text = os.environ.get("AUTOJOBS_RESULT_PATH", "")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", run_id):
        raise ValueError("缺少有效的本轮运行标识。")
    target = Path(target_text)
    if not target_text or not target.is_absolute() or not target.parent.is_dir():
        raise ValueError("缺少有效的本轮结果路径。")
    if status not in {"success", "failed"} or not isinstance(message, str) or not message.strip():
        raise ValueError("结果状态与说明无效。")
    if len(message) > 4096 or (error is not None and not isinstance(error, dict)):
        raise ValueError("结果说明或诊断格式无效。")
    payload = json.dumps(
        {"protocol_version": "0.1", "run_id": run_id, "status": status,
         "message": message, "result": result, "error": error},
        ensure_ascii=False, allow_nan=False,
    ).encode("utf-8")
    if len(payload) > 1024 * 1024:
        raise ValueError("最终结果不能超过 1 MiB。")
    descriptor, temporary = tempfile.mkstemp(prefix=".result-", suffix=".tmp", dir=target.parent)
    temporary_path = Path(temporary)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary_path, target)
    finally:
        temporary_path.unlink(missing_ok=True)
