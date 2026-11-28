"""远程执行协议的有界 HTTP 边界，不回显令牌或服务端内容。"""

from __future__ import annotations

import json
import time
from typing import Any

import httpx
from autojobs_protocol.artifacts import MAX_PACKAGE_BYTES, RunCommand
from pydantic import ValidationError

from autojobs_agent.cloud.client import DeviceClient
from autojobs_agent.cloud.errors import CloudError
from autojobs_agent.cloud.tls import certificate_error, certificate_verification_failed
from autojobs_agent.contracts import parse_json


class ExecutionClient(DeviceClient):
    def exchange(self, method: str, path: str, token: str, *,
                 payload: dict[str, Any] | None = None, binary: bool = False) -> Any:
        limit = MAX_PACKAGE_BYTES if binary else 2 * 1024 * 1024
        headers = {"Authorization": f"Bearer {token}", "Accept-Encoding": "identity"}
        if payload is not None:
            headers["Content-Type"] = "application/json"
        started = time.monotonic()
        try:
            with self._http.stream(method, path, headers=headers,
                                   content=json.dumps(payload, allow_nan=False, ensure_ascii=False).encode("utf-8") if payload is not None else None) as response:
                if response.status_code == 401:
                    raise CloudError("DEVICE_UNAUTHORIZED", "设备连接已撤销。")
                if response.status_code not in (200, 201):
                    raise CloudError("COMMAND_REJECTED", "中台未接受执行请求，稍后核对。")
                if response.headers.get("content-encoding", "identity") != "identity":
                    raise CloudError("INVALID_RESPONSE", "不支持压缩响应。")
                contents = bytearray()
                for chunk in response.iter_bytes():
                    contents.extend(chunk)
                    if len(contents) > limit or time.monotonic() - started > 30:
                        raise CloudError("RESPONSE_LIMIT", "执行响应超过容量或时间限制。")
                return bytes(contents) if binary else parse_json(bytes(contents), limit=limit)
        except httpx.HTTPError as exc:
            if certificate_verification_failed(exc):
                raise certificate_error() from None
            raise CloudError("NETWORK_UNAVAILABLE", "执行端暂时无法连接中台。") from None

    def command(self, token: str) -> RunCommand | None:
        response = self.exchange("GET", "/api/agent/commands", token)
        try:
            if not isinstance(response, dict) or set(response) != {"command"}:
                raise ValueError
            return RunCommand.model_validate(response["command"]) if response["command"] else None
        except (ValueError, ValidationError):
            raise CloudError("INVALID_COMMAND", "中台指令字段不符合协议。") from None
