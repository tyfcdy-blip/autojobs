"""M1A 接入和设备心跳：只交换状态摘要，不把心跳当作业务结果。"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

MAX_SEQUENCE = 2**53 - 1
DeviceId = Annotated[
    str, Field(pattern=r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
]
SecretToken = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{43}$")]


class ProtocolModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


def plain_text(value: str) -> str:
    if not value.strip() or any(ord(character) < 32 or ord(character) == 127 for character in value):
        raise ValueError("文本不能为空或包含控制字符")
    try:
        value.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise ValueError("文本必须可编码为 UTF-8") from exc
    return value


class MachineInfo(ProtocolModel):
    hostname: str = Field(min_length=1, max_length=128)
    os_version: str = Field(min_length=1, max_length=128)
    python_version: str = Field(min_length=1, max_length=32)
    agent_version: str = Field(min_length=1, max_length=32)

    _plain = field_validator("hostname", "os_version", "python_version", "agent_version")(
        plain_text
    )


class ActiveRun(ProtocolModel):
    run_id: str = Field(min_length=1, max_length=128)
    task_id: str = Field(min_length=1, max_length=128)
    state: Literal["starting", "running", "stopping", "reconciling"]

    _plain = field_validator("run_id", "task_id")(plain_text)


class RegisterRequest(ProtocolModel):
    pairing_code: SecretToken
    machine: MachineInfo


class RegisterResponse(ProtocolModel):
    device_id: DeviceId
    device_token: SecretToken
    device_name: str = Field(min_length=1, max_length=80)
    heartbeat_interval_seconds: int = Field(ge=1, le=300)
    offline_after_seconds: int = Field(ge=2, le=3600)

    _plain = field_validator("device_name")(plain_text)


class DeviceIdentity(ProtocolModel):
    device_id: DeviceId
    device_name: str = Field(min_length=1, max_length=80)
    last_sequence: int = Field(ge=0, le=MAX_SEQUENCE)
    heartbeat_interval_seconds: int = Field(ge=1, le=300)
    offline_after_seconds: int = Field(ge=2, le=3600)

    _plain = field_validator("device_name")(plain_text)


class Heartbeat(ProtocolModel):
    protocol_version: Literal["0.1"]
    sequence: int = Field(ge=1, le=MAX_SEQUENCE)
    worker_online: bool
    active_run: ActiveRun | None
    machine: MachineInfo


class HeartbeatReceipt(ProtocolModel):
    accepted_sequence: int = Field(ge=1, le=MAX_SEQUENCE)
    received_at: str = Field(min_length=20, max_length=40)
    heartbeat_interval_seconds: int = Field(ge=1, le=300)

    @field_validator("received_at")
    @classmethod
    def require_utc(cls, value: str) -> str:
        instant = datetime.fromisoformat(value)
        if instant.tzinfo is None or instant.utcoffset() != timedelta(0):
            raise ValueError("接收时间必须明确为 UTC")
        return value
