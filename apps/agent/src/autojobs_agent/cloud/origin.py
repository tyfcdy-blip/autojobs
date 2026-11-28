"""中台连接基址支持安全应用前缀；保留 server_origin 名称以兼容已有调用。"""

from __future__ import annotations

import ipaddress
import re
from urllib.parse import urlsplit

from autojobs_agent.cloud.errors import CloudError


def server_origin(value: str) -> str:
    try:
        if not value or len(value) > 2048 or any(ord(c) <= 32 or ord(c) == 127 for c in value):
            raise ValueError
        if "\\" in value or "?" in value or "#" in value:
            raise ValueError
        parsed = urlsplit(value)
        host = parsed.hostname
        if parsed.scheme not in {"https", "http"} or not host:
            raise ValueError
        # 在 URL 归一化前拒绝编码、点段和空路径段，避免不同代理解释成其他应用。
        if not re.fullmatch(r"(?:/[A-Za-z0-9_-]+)*/?", parsed.path):
            raise ValueError
        if parsed.username is not None or parsed.password is not None or "%" in host:
            raise ValueError
        port = parsed.port
        if port is not None and not 1 <= port <= 65535:
            raise ValueError
        try:
            loopback = ipaddress.ip_address(host).is_loopback
        except ValueError:
            loopback = host == "localhost"
        if parsed.scheme == "http" and not loopback:
            raise ValueError
        host = f"[{host}]" if ":" in host else host.encode("idna").decode("ascii")
        return (f"{parsed.scheme}://{host}" + (f":{port}" if port is not None else "")
                + parsed.path.rstrip("/"))
    except (ValueError, UnicodeError):
        raise CloudError("INVALID_SERVER_URL", "中台地址必须使用 HTTPS，可包含安全应用路径；本机调试可用 loopback HTTP，不得包含账号、查询、片段或编码路径。") from None
