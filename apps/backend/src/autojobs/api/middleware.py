"""拒绝非预期来源、非 JSON 写入和超限请求；从不回显请求内容。"""

import re

from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

MAX_BODY_BYTES = 65536


class RequestBoundary:
    def __init__(self, app: ASGIApp, allowed_origins: list[str]) -> None:
        self.app = app
        self.allowed_origins = allowed_origins

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = {key.lower(): value for key, value in scope.get("headers", [])}
        external_api = scope["path"].startswith("/api/open/v1/")
        if external_api:
            # 机器调用由独立Bearer依赖鉴权；显式浏览器来源仍需合法，不能扩大Cookie入口。
            origin = headers.get(b"origin")
            if origin is not None and origin.decode("latin-1") not in self.allowed_origins:
                await self.reject(scope, receive, send, 403, "ORIGIN_REJECTED", "请求来源未获允许。")
                return
        if scope["path"] == "/api/mcp/":
            # MCP 使用独立 Bearer 鉴权及 SDK 28MiB 有界读取；其它 REST 写入边界不变。
            # 非浏览器可不带 Origin，浏览器来源仍必须显式列入白名单。
            origin = headers.get(b"origin")
            if origin is not None and origin.decode("latin-1") not in self.allowed_origins:
                await self.reject(scope, receive, send, 403, "ORIGIN_REJECTED", "请求来源未获允许。")
                return
            await self.app(scope, receive, send)
            return
        upload = scope["method"] == "POST" and re.fullmatch(
            r"/api/tasks/[0-9a-f-]{36}/versions", scope["path"]
        )
        event = scope["method"] == "POST" and re.fullmatch(
            r"/api/agent/runs/[0-9a-f-]{36}/events", scope["path"]
        )
        body_limit = 20 * 1024 * 1024 if upload else (1200000 if event else MAX_BODY_BYTES)
        if scope["method"] in {"POST", "PUT", "PATCH", "DELETE"}:
            path = scope["path"]
            browser_write = (
                path.startswith("/api/") and not path.startswith("/api/agent/")
                and not external_api
            )
            if (
                browser_write
                and headers.get(b"origin", b"").decode("latin-1") not in self.allowed_origins
            ):
                await self.reject(
                    scope, receive, send, 403, "ORIGIN_REJECTED", "请求来源未获允许。"
                )
                return
            content_type = (
                headers.get(b"content-type", b"").decode("latin-1").split(";")[0].strip().lower()
            )
            allowed_types = (
                {"application/zip", "application/octet-stream"} if upload else {"application/json"}
            )
            if content_type not in allowed_types:
                await self.reject(
                    scope, receive, send, 415, "JSON_REQUIRED", "请求必须使用 JSON 格式。"
                )
                return
        # 有界缓存同时覆盖 Content-Length 缺失和分块传输，不信任客户端声明大小。
        chunks: list[bytes] = []
        size = 0
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            chunk = message.get("body", b"")
            size += len(chunk)
            if size > body_limit:
                await self.reject(
                    scope, receive, send, 413, "REQUEST_TOO_LARGE", "请求内容超过大小限制。"
                )
                return
            chunks.append(chunk)
            if not message.get("more_body", False):
                break
        body = b"".join(chunks)
        delivered = False

        async def buffered_receive() -> Message:
            nonlocal delivered
            if not delivered:
                delivered = True
                return {"type": "http.request", "body": body, "more_body": False}
            return await receive()

        async def protected_send(message: Message) -> None:
            if message["type"] == "http.response.start":
                message["headers"] = list(message.get("headers", [])) + [
                    (b"cache-control", b"no-store"),
                    (b"x-content-type-options", b"nosniff"),
                ]
            await send(message)

        await self.app(scope, buffered_receive, protected_send)

    @staticmethod
    async def reject(
        scope: Scope, receive: Receive, send: Send, status: int, code: str, message: str
    ) -> None:
        response = JSONResponse(
            {"error": {"code": code, "message": message}},
            status_code=status,
            headers={"Cache-Control": "no-store"},
        )
        await response(scope, receive, send)
