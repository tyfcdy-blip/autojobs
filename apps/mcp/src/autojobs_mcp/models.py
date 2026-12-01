"""MCP 输入声明；通用参数复用协议，定时业务规则由中台裁决。"""

from typing import Annotated, Literal

from autojobs_protocol.models import DeviceId, ProtocolModel, plain_text
from autojobs_protocol.parameters import TaskParameter, validate_parameters
from pydantic import Field, field_validator

Page = Annotated[int, Field(strict=True, ge=1, le=2147483647)]
PageSize = Annotated[int, Field(strict=True, ge=1, le=100)]
Identifier = DeviceId
Name = Annotated[str, Field(strict=True, min_length=1, max_length=80)]
RunState = Literal[
    "queued", "starting", "running", "stopping", "reconciling", "succeeded", "failed",
    "queue_expired", "cancelled", "stopped", "timed_out", "missed",
]


class CreateTask(ProtocolModel):
    name: Name
    device_id: Identifier
    python: str = Field(min_length=1, max_length=2048)
    queue_timeout_seconds: float = Field(ge=1, le=31536000, allow_inf_nan=False)
    timeout_seconds: float = Field(default=86400, ge=1, le=31536000, allow_inf_nan=False)
    stop_grace_seconds: float = Field(default=10, ge=0, le=300, allow_inf_nan=False)
    notify_success: bool = False
    schedule_times: list[str] = Field(default_factory=list, max_length=24)
    schedule_enabled: Literal[False] = False
    schedule_mode: Literal["daily", "cron"] = "daily"
    schedule_cron: str = Field(default="", max_length=160)
    parameters: list[TaskParameter] = Field(default_factory=list, max_length=64)

    _plain = field_validator("name")(plain_text)
    _parameters = field_validator("parameters")(validate_parameters)


class UpdateTask(ProtocolModel):
    """完整显式更新，不让 MCP 隐式补默认值或用旧 GET 覆盖并发编辑。"""

    name: Name
    device_id: Identifier
    python: str = Field(min_length=1, max_length=2048)
    queue_timeout_seconds: float = Field(ge=1, le=31536000, allow_inf_nan=False)
    timeout_seconds: float = Field(ge=1, le=31536000, allow_inf_nan=False)
    stop_grace_seconds: float = Field(ge=0, le=300, allow_inf_nan=False)
    notify_success: bool
    schedule_times: list[str] = Field(max_length=24)
    schedule_enabled: bool
    schedule_mode: Literal["daily", "cron"]
    schedule_cron: str = Field(max_length=160)
    parameters: list[TaskParameter] = Field(max_length=64)

    _plain = field_validator("name")(plain_text)
    _parameters = field_validator("parameters")(validate_parameters)
