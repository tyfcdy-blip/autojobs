"""配对只创建身份，不创建账本、不运行任务，也不覆盖旧凭据。"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from typing import Any

from autojobs_protocol.models import RegisterRequest
from pydantic import ValidationError

from autojobs_agent.cloud.client import DeviceClient, machine_info
from autojobs_agent.cloud.credentials import CredentialStore, Registration
from autojobs_agent.cloud.errors import CloudError
from autojobs_agent.cloud.origin import server_origin
from autojobs_agent.cloud.state import STATUS_FILE, ConnectionState
from autojobs_agent.cloud.tls import read_ca_file
from autojobs_agent.runtime import atomic_json
from autojobs_agent.windows.mutex import MachineMutex


def pair_device(state_dir: Path, server_url: str, read_code: Callable[[], str], *,
                ca_file: Path | None = None,
                client_factory: Callable[..., DeviceClient] = DeviceClient) -> dict[str, Any]:
    import time

    origin = server_origin(server_url)
    ca_pem = read_ca_file(ca_file)
    store = CredentialStore(state_dir)
    with MachineMutex():
        if store.exists():
            raise CloudError("ALREADY_PAIRED", "此状态目录已有设备配对，不能覆盖；撤销后仍保留诊断记录。")
        try:
            request = RegisterRequest(pairing_code=read_code(), machine=machine_info())
        except ValidationError:
            raise CloudError("INVALID_PAIRING_CODE", "配对码格式无效，请从中台复制完整的有效配对码。") from None
        client = client_factory(origin) if ca_pem is None else client_factory(origin, ca_pem=ca_pem)
        try:
            response = client.register(request)
        finally:
            client.close()
        registration = Registration(server_url=origin, identity=response, ca_pem=ca_pem)
        try:
            store.save(registration, create=True)
        except CloudError:
            raise CloudError("PAIRING_SAVE_FAILED", "中台已登记设备，但本机凭据保存失败；请先在中台撤销刚登记的设备，再检查磁盘和权限。") from None
        state = ConnectionState(
            status="paired", device_id=response.device_id, device_name=response.device_name,
            server_url=origin, updated_at=time.time(), offline_after_seconds=response.offline_after_seconds,
        )
        atomic_json(state_dir / STATUS_FILE, state.model_dump())
        return state.model_dump()
