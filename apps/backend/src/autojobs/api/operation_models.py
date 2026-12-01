"""后台表单和设备事件边界。"""

import json
import re
from pathlib import PureWindowsPath
from typing import Any, Literal

from autojobs_protocol.models import DeviceId, ProtocolModel, plain_text
from autojobs_protocol.parameters import TaskParameter, validate_parameters
from pydantic import Field, field_validator

from autojobs.services.schedules import validate_cron


class TaskInput(ProtocolModel):
    name: str = Field(min_length=1, max_length=80)
    device_id: DeviceId
    python: str = Field(min_length=1, max_length=2048)
    queue_timeout_seconds: float = Field(ge=1, le=31536000, allow_inf_nan=False)
    timeout_seconds: float = Field(default=86400, ge=1, le=31536000, allow_inf_nan=False)
    stop_grace_seconds: float = Field(default=10, ge=0, le=300, allow_inf_nan=False)
    notify_success: bool = False
    schedule_times: list[str] = Field(default_factory=list, max_length=24)
    schedule_enabled: bool = False
    schedule_mode: Literal["daily", "cron"] = "daily"
    schedule_cron: str = Field(default="", max_length=160)
    parameters: list[TaskParameter] = Field(default_factory=list, max_length=64)

    _plain = field_validator("name")(plain_text)
    _parameters = field_validator("parameters")(validate_parameters)
    _cron = field_validator("schedule_cron")(validate_cron)

    @field_validator("python")
    @classmethod
    def python_path(cls, value: str) -> str:
        path = PureWindowsPath(value)
        if not path.is_absolute() or path.name.lower() != "python.exe" or "\x00" in value:
            raise ValueError("需要 Windows python.exe 完整路径")
        return value

    @field_validator("schedule_times")
    @classmethod
    def daily_times(cls, values: list[str]) -> list[str]:
        if len(set(values)) != len(values) or any(
            re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", value) is None for value in values
        ):
            raise ValueError("每日时间必须是唯一 HH:mm")
        return sorted(values)


class OperationInput(ProtocolModel):
    request_id: DeviceId


class RunInput(OperationInput):
    parameters: list[TaskParameter] | None = Field(default=None, max_length=64)

    @field_validator("parameters")
    @classmethod
    def valid_parameters(cls, value: list[TaskParameter] | None) -> list[TaskParameter] | None:
        return validate_parameters(value) if value is not None else None


class ScriptOutcome(ProtocolModel):
    protocol_version: Literal["0.1"]
    run_id: DeviceId
    status: Literal["success", "failed"]
    message: str = Field(min_length=1, max_length=4096)
    result: Any
    error: dict[str, Any] | None = None

    @field_validator("message")
    @classmethod
    def valid_message(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("结果说明不能为空")
        value.encode("utf-8")
        return value


class EventInput(ProtocolModel):
    sequence: int = Field(ge=1, le=2147483647)
    state: Literal[
        "queued",
        "starting",
        "running",
        "stopping",
        "reconciling",
        "succeeded",
        "failed",
        "cancelled",
        "queue_expired",
        "stopped",
        "timed_out",
    ]
    detail: dict[str, Any]
    logs: str = Field(default="", max_length=32768)

    @field_validator("detail")
    @classmethod
    def bounded_result(cls, value: dict[str, Any]) -> dict[str, Any]:
        if len(json.dumps(value, ensure_ascii=False, allow_nan=False).encode("utf-8")) > 1100000:
            raise ValueError("结果过大")
        if not isinstance(value.get("message", ""), str) or len(value.get("message", "")) > 4096:
            raise ValueError("结果说明过大")
        if value.get("result") is not None and not isinstance(value["result"], dict):
            raise ValueError("结果须为脚本协议或环境报告对象")
        code = value.get("error_code")
        if code is not None and (not isinstance(code, str) or len(code) > 128):
            raise ValueError("错误码无效")
        if "process_exited" in value and type(value["process_exited"]) is not bool:
            raise ValueError("进程清理确认必须是布尔值")
        if value.get("exit_code") is not None and type(value["exit_code"]) is not int:
            raise ValueError("退出码必须是整数")
        return value


class ChannelInput(ProtocolModel):
    offline_delay_seconds: int | None = Field(default=None, ge=60, le=86400, strict=True)
    name: str = Field(min_length=1, max_length=80)
    webhook: str | None = Field(default=None, max_length=2048)
    secret: str | None = Field(default=None, max_length=256)
    enabled: bool = True

    _plain = field_validator("name")(plain_text)
