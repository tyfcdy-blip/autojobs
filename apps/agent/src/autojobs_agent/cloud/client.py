"""有界的设备 API 客户端；每次方法只尝试一次，由后台报告器安排重试。"""

from __future__ import annotations

import platform
import socket
import time
from importlib.metadata import version
from typing import TypeVar

import httpx
from autojobs_protocol.models import (
    DeviceIdentity,
    Heartbeat,
    HeartbeatReceipt,
    MachineInfo,
    ProtocolModel,
    RegisterRequest,
    RegisterResponse,
)
from pydantic import ValidationError

from autojobs_agent.cloud.errors import CloudError
from autojobs_agent.cloud.origin import server_origin
from autojobs_agent.cloud.tls import ca_context, certificate_error, certificate_verification_failed

ResponseModel = TypeVar("ResponseModel", bound=ProtocolModel)


def machine_info() -> MachineInfo:
    return MachineInfo(hostname=socket.gethostname(), os_version=platform.platform(),
                       python_version=platform.python_version(), agent_version=version("autojobs-agent"))


class DeviceClient:
    def __init__(self, server_url: str, *, ca_pem: str | None = None,
                 transport: httpx.BaseTransport | None = None) -> None:
        self.origin = server_origin(server_url)
        try:
            verification = ca_context(ca_pem) if ca_pem is not None else True
        except ValueError:
            raise CloudError("INVALID_CA_FILE", "设备绑定的公共 CA 证书无效，未发出网络请求。") from None
        self._http = httpx.Client(
            base_url=self.origin, timeout=httpx.Timeout(10, connect=5, write=5, pool=5),
            follow_redirects=False, verify=verification, trust_env=False, transport=transport,
            limits=httpx.Limits(max_connections=1, max_keepalive_connections=1),
        )

    def close(self) -> None:
        self._http.close()

    def _request(self, method: str, path: str, response_type: type[ResponseModel], *,
                 expected: int = 200, token: str | None = None,
                 payload: ProtocolModel | None = None) -> ResponseModel:
        headers = {"Accept": "application/json", "Accept-Encoding": "identity"}
        if token is not None:
            headers["Authorization"] = f"Bearer {token}"
        if payload is not None:
            headers["Content-Type"] = "application/json"
        started = time.monotonic()
        try:
            with self._http.stream(method, path, headers=headers,
                                   content=payload.model_dump_json() if payload is not None else None) as response:
                if response.status_code == 401:
                    raise CloudError("DEVICE_UNAUTHORIZED", "设备凭据已失效或被撤销，已停止上报。")
                if response.status_code == 409:
                    raise CloudError("HEARTBEAT_CONFLICT", "心跳序号冲突，将重新核对设备身份。")
                if response.status_code != expected:
                    code = "REDIRECT_REJECTED" if response.is_redirect else "SERVER_REJECTED"
                    raise CloudError(code, "中台拒绝了请求；未跟随重定向，也未回显响应内容。")
                # 禁止压缩体避免解压膨胀；按块限制长度，另限制持续传输总时长。
                if response.headers.get("content-encoding", "identity") != "identity":
                    raise CloudError("INVALID_RESPONSE", "中台响应格式无效。")
                chunks = bytearray()
                for chunk in response.iter_bytes():
                    if time.monotonic() - started > 20:
                        raise CloudError("NETWORK_TIMEOUT", "中台响应超时，稍后重试。")
                    chunks.extend(chunk)
                    if len(chunks) > 65_536:
                        raise CloudError("INVALID_RESPONSE", "中台响应超过允许长度。")
                return response_type.model_validate_json(bytes(chunks))
        except httpx.TimeoutException:
            raise CloudError("NETWORK_TIMEOUT", "中台连接超时，本地任务继续运行。") from None
        except httpx.HTTPError as exc:
            if certificate_verification_failed(exc):
                raise certificate_error() from None
            raise CloudError("NETWORK_UNAVAILABLE", "无法连接中台，本地任务继续运行。") from None
        except (ValidationError, ValueError):
            raise CloudError("INVALID_RESPONSE", "中台响应格式无效，未更新设备身份或确认序号。") from None

    def register(self, request: RegisterRequest) -> RegisterResponse:
        return self._request("POST", "/api/agent/register", RegisterResponse,
                             expected=201, payload=request)

    def identity(self, token: str) -> DeviceIdentity:
        return self._request("GET", "/api/agent/self", DeviceIdentity, token=token)

    def heartbeat(self, token: str, heartbeat: Heartbeat) -> HeartbeatReceipt:
        receipt = self._request("POST", "/api/agent/heartbeat", HeartbeatReceipt,
                                token=token, payload=heartbeat)
        if receipt.accepted_sequence != heartbeat.sequence:
            raise CloudError("INVALID_RESPONSE", "中台确认序号不匹配，将核对设备序号后重新上报。")
        return receipt
