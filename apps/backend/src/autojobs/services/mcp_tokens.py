"""令牌生命周期、固定授权档位和内部请求身份；不接收外部身份头。"""

import re
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from autojobs.errors import ServiceError
from autojobs.persistence.mcp_tokens import McpToken
from autojobs.persistence.models import User
from autojobs.services.access import Actor, as_actor
from autojobs.services.auth import audit, digest

PROFILES: dict[str, tuple[str, ...]] = {
    "readonly": ("read",),
    "operator": ("read", "tasks:write", "runs:execute"),
    "admin": ("read", "tasks:write", "runs:execute", "devices:manage", "notifications:manage"),
}
SCOPE_KEY = "autojobs.mcp_principal"
TOKEN_PATTERN = re.compile(r"ajm_[A-Za-z0-9_-]{43}\Z")
UUID_PATH = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"


@dataclass(frozen=True)
class McpPrincipal:
    token_id: str
    token_hash: str
    user_id: str


def data_scope(record: McpToken) -> Literal["personal", "platform"]:
    if record.data_scope not in {"personal", "platform"}:
        raise ServiceError(401, "MCP_TOKEN_INVALID", "MCP 令牌范围无效。")
    return "platform" if record.data_scope == "platform" else "personal"


def view(record: McpToken, username: str | None = None) -> dict[str, Any]:
    return {
        "id": record.id, "name": record.name, "prefix": record.prefix,
        "profile": record.profile, "scopes": record.scopes, "created_by": record.created_by,
        "data_scope": record.data_scope, "created_by_username": username,
        "created_at": record.created_at.isoformat(), "expires_at": record.expires_at.isoformat(),
        "revoked_at": record.revoked_at.isoformat() if record.revoked_at else None,
        "last_used_at": record.last_used_at.isoformat() if record.last_used_at else None,
    }


def create(
    db: Session, user: User | Actor, name: str, profile: str, expires_in_days: int, now: datetime,
    *, data_scope: str | None = None,
) -> dict[str, Any]:
    # 即使调用者绕过 HTTP model，也不能生成未定义权限。
    if profile not in PROFILES or not 1 <= expires_in_days <= 365:
        raise ServiceError(422, "INVALID_MCP_TOKEN", "令牌权限或有效期无效。")
    requested_scope = data_scope or ("platform" if profile == "admin" else "personal")
    if (requested_scope not in {"personal", "platform"}
            or (profile == "operator" and requested_scope != "personal")
            or (profile == "admin" and requested_scope != "platform")
            or (requested_scope == "platform" and not as_actor(user).platform_access)):
        raise ServiceError(403, "MCP_SCOPE_DENIED", "当前账号不能创建该权限范围的令牌。")
    token = "ajm_" + secrets.token_urlsafe(32)
    record = McpToken(
        name=name, token_hash=digest(token), prefix=token[:12], profile=profile,
        data_scope=requested_scope,
        scopes=list(PROFILES[profile]), created_by=user.id, created_at=now,
        expires_at=now + timedelta(days=expires_in_days),
    )
    db.add(record)
    db.flush()
    audit(db, now, "mcp_token_created", user.id, record.id)
    db.commit()
    return {"token": token, "record": view(record, user.username)}


def revoke(db: Session, identifier: str, user: User | Actor, now: datetime) -> McpToken:
    query = select(McpToken).where(McpToken.id == identifier)
    if not as_actor(user).platform_access:
        query = query.where(McpToken.created_by == user.id)
    record = db.scalar(query.with_for_update())
    if record is None:
        raise ServiceError(404, "MCP_TOKEN_NOT_FOUND", "令牌不存在。")
    if record.revoked_at is None:
        record.revoked_at = now
        audit(db, now, "mcp_token_revoked", user.id, record.id)
        db.commit()
    return record


def required_scope(method: str, path: str) -> str:
    """显式白名单不包含登录、执行端协议和令牌管理，防止权限自举。"""
    if method == "GET" and any(re.fullmatch(pattern, path) for pattern in (
        r"/(overview|task-overview|devices|tasks|runs|notifications|notifications/channels)",
        rf"/(devices|tasks|runs)/{UUID_PATH}", rf"/tasks/{UUID_PATH}/versions",
    )):
        return "read"
    if ((method == "POST" and path == "/tasks")
            or (method in {"PUT", "DELETE"} and re.fullmatch(rf"/tasks/{UUID_PATH}", path))
            or (method == "POST" and re.fullmatch(rf"/tasks/{UUID_PATH}/versions", path))):
        return "tasks:write"
    if method == "POST" and any(re.fullmatch(pattern, path) for pattern in (
        rf"/tasks/{UUID_PATH}/(runs|environment/(check|prepare))",
        rf"/runs/{UUID_PATH}/(stop|cancel)",
    )):
        return "runs:execute"
    if method == "POST" and (path == "/devices/pairing-codes"
            or re.fullmatch(rf"/devices/{UUID_PATH}/revoke", path)):
        return "devices:manage"
    if ((method == "POST" and path == "/notifications/channels")
            or (method in {"PUT", "DELETE"} and re.fullmatch(rf"/notifications/channels/{UUID_PATH}", path))
            or (method == "POST"
                and re.fullmatch(rf"/notifications/channels/{UUID_PATH}/test", path))):
        return "notifications:manage"
    raise ServiceError(403, "MCP_SCOPE_DENIED", "该操作不在 MCP 许可范围。")


def authenticate(
    db: Session, principal: McpPrincipal, now: datetime, scope: str,
) -> tuple[McpToken, User]:
    # 共享锁持有至业务事务结束：撤销返回后，后续调用不能沿用旧身份。
    # 用户→令牌的固定锁序与账号停用/改角色一致，账号变更需等待已授权事务结束。
    user = db.scalar(select(User).where(User.id == principal.user_id, User.is_active.is_(True))
                     .with_for_update(read=True).execution_options(populate_existing=True))
    record = db.scalar(
        select(McpToken).where(
            McpToken.id == principal.token_id, McpToken.token_hash == principal.token_hash,
            McpToken.created_by == principal.user_id, McpToken.revoked_at.is_(None),
            McpToken.expires_at > now,
        ).with_for_update(read=True).execution_options(populate_existing=True)
    )
    if (user is None or record is None
            or (record.data_scope == "platform" and user.role != "admin")):
        raise ServiceError(401, "MCP_TOKEN_INVALID", "MCP 令牌无效或已失效。")
    data_scope(record)
    if scope not in record.scopes:
        raise ServiceError(403, "MCP_SCOPE_DENIED", "MCP 令牌没有该操作权限。")
    return record, user
