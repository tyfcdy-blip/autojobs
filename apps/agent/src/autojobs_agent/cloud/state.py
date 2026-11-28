"""无凭据的连接状态投影；损坏或过期时不能继续声称已连接。"""

from __future__ import annotations

import time
from pathlib import Path
from typing import Any, Literal

from autojobs_protocol.models import DeviceId, ProtocolModel, plain_text
from pydantic import Field, ValidationError, field_validator

from autojobs_agent.cloud.credentials import REGISTRATION_FILE
from autojobs_agent.cloud.errors import CloudError
from autojobs_agent.cloud.origin import server_origin
from autojobs_agent.contracts import ProtocolError, read_json_file, require_plain_path
from autojobs_agent.windows.files import snapshot_lock

STATUS_FILE = "cloud-status.json"


class ConnectionState(ProtocolModel):
    status: Literal["unpaired", "paired", "connecting", "connected", "offline", "revoked", "error"]
    device_id: DeviceId | None = None
    device_name: str | None = Field(default=None, max_length=80)
    server_url: str | None = None
    last_success_at: float | None = Field(default=None, ge=0, allow_inf_nan=False)
    updated_at: float = Field(ge=0, allow_inf_nan=False)
    offline_after_seconds: int = Field(default=60, ge=2, le=3600)
    error_code: str | None = Field(default=None, pattern=r"^[A-Z][A-Z_]{0,63}$")

    @field_validator("device_name", "server_url")
    @classmethod
    def plain_optional(cls, value: str | None) -> str | None:
        return plain_text(value) if value is not None else None

    @field_validator("server_url")
    @classmethod
    def origin_optional(cls, value: str | None) -> str | None:
        return server_origin(value) if value is not None else None


def connection_state(state_dir: Path, *, worker_online: bool) -> dict[str, Any]:
    try:
        with snapshot_lock(state_dir / REGISTRATION_FILE):
            registered = require_plain_path(state_dir / REGISTRATION_FILE).exists()
        with snapshot_lock(state_dir / STATUS_FILE):
            path = require_plain_path(state_dir / STATUS_FILE)
            if not registered:
                return ConnectionState(status="unpaired", updated_at=time.time()).model_dump()
            if not path.exists():
                return ConnectionState(status="paired", updated_at=time.time()).model_dump()
            contents = read_json_file(path, limit=8192)
        state = ConnectionState.model_validate(contents)
        age = time.time() - state.updated_at
        if state.status in {"connecting", "connected"} and (
            not worker_online or not 0 <= age < state.offline_after_seconds
        ):
            state = state.model_copy(update={"status": "offline"})
        return state.model_dump()
    except (OSError, ProtocolError, CloudError, ValidationError):
        return ConnectionState(status="error", error_code="CONNECTION_STATE_INVALID",
                               updated_at=time.time()).model_dump()
