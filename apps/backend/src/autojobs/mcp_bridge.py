"""远程 MCP 的受控内桥；复用真实 REST 状态裁决，不访问外部网络。"""

import logging
from typing import Any

import httpx
from autojobs_mcp.client import AutoJobsError
from autojobs_mcp.server import create_server
from fastapi import FastAPI
from mcp.server.auth.middleware.auth_context import AuthContextMiddleware, get_access_token
from mcp.server.auth.middleware.bearer_auth import BearerAuthBackend, RequireAuthMiddleware
from mcp.server.auth.provider import AccessToken
from mcp.server.transport_security import TransportSecuritySettings
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from starlette.applications import Starlette
from starlette.concurrency import run_in_threadpool
from starlette.middleware.authentication import AuthenticationMiddleware
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from autojobs.errors import ServiceError
from autojobs.persistence.mcp_tokens import McpToken
from autojobs.persistence.models import User
from autojobs.services import mcp_tokens
from autojobs.services.auth import audit, digest


class McpDispatcher:
    """使用 ASGI 生命周期传入的 transport，禁止跨循环复用 SDK task group。"""

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        transport = scope.get("state", {}).get("autojobs_mcp_transport")
        if transport is None:
            response = JSONResponse({"error": "MCP_NOT_STARTED"}, status_code=503)
            await response(scope, receive, send)
            return
        await transport(scope, receive, send)


class TokenVerifier:
    def __init__(self, app: FastAPI) -> None:
        self.app = app

    def _verify(self, token: str) -> AccessToken | None:
        if mcp_tokens.TOKEN_PATTERN.fullmatch(token) is None:
            return None
        now = self.app.state.clock()
        with self.app.state.database.sessions() as db:
            identity = db.execute(select(McpToken.id, McpToken.created_by).where(
                McpToken.token_hash == digest(token))).first()
            if identity is None:
                return None
            user = db.scalar(select(User).where(User.id == identity.created_by,
                User.is_active.is_(True)).with_for_update(read=True))
            if user is None:
                return None
            record = db.scalar(select(McpToken).where(McpToken.id == identity.id,
                McpToken.token_hash == digest(token), McpToken.revoked_at.is_(None),
                McpToken.expires_at > now).with_for_update())
            if record is None or (record.data_scope == "platform" and user.role != "admin"):
                return None
            record.last_used_at = now
            audit(db, now, "mcp_token_used", record.created_by, record.id)
            db.commit()
            # 令牌原文只传递给当前请求的 SDK 身份上下文，不持久化或返回工具。
            return AccessToken(token=token, client_id=record.id, subject=record.created_by,
                               scopes=record.scopes)

    async def verify_token(self, token: str) -> AccessToken | None:
        try:
            return await run_in_threadpool(self._verify, token)
        except SQLAlchemyError:
            logging.getLogger("autojobs.mcp").error("mcp_token_verification_unavailable")
            return None


class _PrincipalApp:
    """该 scope 对象只能由服务端代码注入，任何 HTTP 身份头都不会被转换成它。"""

    def __init__(self, app: ASGIApp, principal: mcp_tokens.McpPrincipal) -> None:
        self.app, self.principal = app, principal

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        scope = {**scope, mcp_tokens.SCOPE_KEY: self.principal}
        await self.app(scope, receive, send)


class RestBridge:
    def __init__(self, app: FastAPI) -> None:
        self.app = app

    @staticmethod
    def _principal() -> mcp_tokens.McpPrincipal:
        access = get_access_token()
        if access is None or access.subject is None:
            raise AutoJobsError("MCP_TOKEN_INVALID", "MCP 令牌无效或已失效。")
        return mcp_tokens.McpPrincipal(access.client_id, digest(access.token), access.subject)

    def _authorize(self, principal: mcp_tokens.McpPrincipal, method: str, path: str) -> None:
        required = mcp_tokens.required_scope(method, path)
        with self.app.state.database.sessions() as db:
            mcp_tokens.authenticate(db, principal, self.app.state.clock(), required)

    async def authorize(self, method: str, path: str) -> None:
        try:
            await run_in_threadpool(self._authorize, self._principal(), method,
                                    "/" + path.removeprefix("/"))
        except ServiceError as exc:
            raise AutoJobsError(exc.code, exc.message) from None
        except SQLAlchemyError:
            raise AutoJobsError("MCP_REQUEST_FAILED", "暂时无法校验权限，请稍后重试。") from None

    def _session(self, principal: mcp_tokens.McpPrincipal) -> dict[str, Any]:
        with self.app.state.database.sessions() as db:
            record, user = mcp_tokens.authenticate(db, principal, self.app.state.clock(), "read")
            return {"user": {"id": user.id, "username": user.username, "role": user.role},
                    "access_profile": record.profile, "data_scope": record.data_scope, "expires_at": record.expires_at.isoformat()}

    async def request(
        self, method: str, path: str, *, json: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None, content: bytes | None = None,
        content_type: str | None = None,
    ) -> dict[str, Any]:
        path = "/" + path.removeprefix("/")
        principal = self._principal()
        try:
            if method == "GET" and path == "/auth/session":
                # 仅合成当前令牌身份，不调用或创建浏览器 Cookie 会话。
                return await run_in_threadpool(self._session, principal)
            mcp_tokens.required_scope(method, path)
        except ServiceError as exc:
            raise AutoJobsError(exc.code, exc.message) from None
        headers = {"Origin": self.app.state.settings.allowed_origins[0],
                   "Content-Type": content_type or "application/json"}
        transport = httpx.ASGITransport(app=_PrincipalApp(self.app, principal))
        # 不发出真实 HTTP，不复制 Cookie，不接受工具提供 URL 或身份头；调用失败不重试写入。
        async with httpx.AsyncClient(transport=transport, base_url="http://mcp.internal",
                                     trust_env=False, follow_redirects=False) as client:
            try:
                response = await client.request(method, "/api" + path, json=json,
                                                params=params, content=content, headers=headers)
            except (httpx.HTTPError, SQLAlchemyError):
                raise AutoJobsError("MCP_REQUEST_FAILED", "操作未确认完成，请查询当前状态后再处理。") from None
        if response.status_code == 204:
            return {}
        if len(response.content) > 4 * 1024 * 1024:
            raise AutoJobsError("MCP_RESPONSE_TOO_LARGE", "结果过大，请减小分页数量或查询单条记录。")
        try:
            result = response.json()
        except ValueError:
            raise AutoJobsError("MCP_INVALID_RESPONSE", "中台返回格式异常，请查询当前状态。") from None
        if not isinstance(result, dict):
            raise AutoJobsError("MCP_INVALID_RESPONSE", "中台返回格式异常。")
        if not 200 <= response.status_code < 300:
            error = result.get("error", {})
            if isinstance(error, dict) and isinstance(error.get("code"), str):
                # 这里只处理本进程受控 API 的 ServiceError / validation handler，不接受外部响应。
                raise AutoJobsError(error["code"], error.get("message", "操作被中台拒绝。"))
            raise AutoJobsError("MCP_REQUEST_FAILED", "操作被中台拒绝。")
        return result


def build_mcp_app(app: FastAPI) -> tuple[Starlette, ASGIApp]:
    from urllib.parse import urlsplit

    origins = app.state.settings.allowed_origins
    hosts = sorted({urlsplit(origin).netloc for origin in origins})
    server = create_server(client=RestBridge(app))
    sdk_app = server.streamable_http_app(
        streamable_http_path="/", stateless_http=True, json_response=True,
        max_request_body_size=28 * 1024 * 1024,
        transport_security=TransportSecuritySettings(allowed_hosts=hosts, allowed_origins=origins),
    )
    # 自签个人令牌不是 OAuth 授权服务器，不注册虚假的 issuer/discovery 端点。
    protected = AuthenticationMiddleware(
        AuthContextMiddleware(RequireAuthMiddleware(sdk_app, [])),
        backend=BearerAuthBackend(TokenVerifier(app)),
    )
    return sdk_app, protected
