"""运行参数的共同边界；前置文件路径指向执行电脑，不属于脚本包。"""

from __future__ import annotations

import json
import math
import re
from pathlib import PureWindowsPath
from typing import Literal, Self

from packaging.version import InvalidVersion, Version
from pydantic import Field, model_validator

from autojobs_protocol.models import ProtocolModel

MAX_PARAMETER_BYTES = 32 * 1024
ParameterKind = Literal[
    "string", "number", "boolean", "input_file", "input_directory", "output_file", "output_directory"
]


def windows_parameter_path(value: str) -> str:
    path = PureWindowsPath(value)
    normalized = value.replace("/", "\\")
    if (not path.is_absolute() or normalized.startswith(("\\\\?\\", "\\\\.\\"))
            or any(ord(char) < 32 or char in '<>"|?*' for char in value)):
        raise ValueError("文件参数需要执行电脑上的普通 Windows 绝对路径。")
    if path.drive.startswith("\\\\") and any(
        part in (".", "..") or ":" in part or part.endswith((" ", "."))
        for part in path.drive[2:].split("\\")
    ):
        raise ValueError("共享路径名称无效。")
    # 拒绝设备名、ADS、歧义段与向上跳转；保留盘符根目录和普通 UNC 共享。
    tail = normalized[len(path.anchor):] if normalized.startswith(path.anchor) else ""
    if (not tail and normalized.rstrip("\\") != path.anchor.rstrip("\\")) or any(
        segment in (".", "..") or ":" in segment or segment.endswith((" ", "."))
        or PureWindowsPath(segment).is_reserved()
        for segment in tail.rstrip("\\").split("\\") if segment
    ):
        raise ValueError("文件参数路径包含不支持的名称。")
    return value


class TaskParameter(ProtocolModel):
    name: str = Field(pattern=r"^[A-Za-z_][A-Za-z0-9_]{0,63}$", max_length=64)
    kind: ParameterKind
    value: str | int | float | bool

    @model_validator(mode="after")
    def typed_value(self) -> Self:
        if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,63}", self.name) is None:
            raise ValueError("参数名称必须是 ASCII 标识符。")
        if self.kind == "number":
            try:
                valid = type(self.value) in (int, float) and math.isfinite(self.value)  # type: ignore[arg-type]
            except OverflowError:
                valid = False
            if valid and isinstance(self.value, (int, float)) and int(self.value) == self.value:
                valid = abs(self.value) <= 2**53 - 1
            if not valid:
                raise ValueError("数字参数必须有限；整数不能超出 ±9007199254740991。")
        elif self.kind == "boolean":
            if type(self.value) is not bool:
                raise ValueError("布尔参数必须为 true 或 false。")
        else:
            if not isinstance(self.value, str) or len(self.value) > 2048:
                raise ValueError("文本参数必须为至多 2048 字符的字符串。")
            self.value.encode("utf-8")
            if self.kind != "string":
                windows_parameter_path(self.value)
        return self


def validate_parameters(values: list[TaskParameter]) -> list[TaskParameter]:
    if len(values) > 64 or len({parameter.name for parameter in values}) != len(values):
        raise ValueError("参数最多 64 项且名称不能重复。")
    if len(json.dumps([value.model_dump() for value in values], ensure_ascii=False,
                      allow_nan=False).encode("utf-8")) > MAX_PARAMETER_BYTES:
        raise ValueError("参数总大小不能超过 32 KiB。")
    return values


def parameters_supported(version: str) -> bool:
    try:
        parsed = Version(version)
        return not parsed.is_prerelease and not parsed.is_devrelease and parsed >= Version("0.3.0")
    except InvalidVersion:
        return False
