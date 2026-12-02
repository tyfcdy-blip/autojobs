"""HTTP令牌的可编辑白名单、账号上限及即时撤销；从不返回已签发原文。"""

import re
import secrets
from datetime import datetime, timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from autojobs.errors import ServiceError
from autojobs.persistence.api_tokens import ApiToken
from autojobs.persistence.models import User
from autojobs.persistence.operations import Task
from autojobs.services.access import Actor, as_actor
from autojobs.services.auth import audit, digest

TOKEN_PATTERN = re.compile(r"ajapi_[A-Za-z0-9_-]{43}\Z")
ALLOWED_SCOPES = {"runs:read", "runs:execute"}


def authorization_snapshot(record: ApiToken) -> dict[str, Any]:
    # 审计只记录可管理的授权策略，不能把凭据摘要或原文带入公开操作记录。
    return {"name": record.name, "data_scope": record.data_scope, "scopes": list(record.scopes),
            "allowed_task_ids": list(record.allowed_task_ids),
            "expires_at": record.expires_at.isoformat(),
            "revoked_at": record.revoked_at.isoformat() if record.revoked_at else None}


def change_details(before: dict[str, Any] | None, record: ApiToken) -> dict[str, Any]:
    after = authorization_snapshot(record)
    previous = set(before["allowed_task_ids"]) if before else set()
    current = set(after["allowed_task_ids"])
    return {"before": before, "after": after, "added_task_ids": sorted(current - previous),
            "removed_task_ids": sorted(previous - current)}


def view(record: ApiToken, username: str | None = None) -> dict[str, Any]:
    return {
        "id": record.id, "name": record.name, "prefix": record.prefix,
        "created_by": record.created_by, "created_by_username": username,
        "data_scope": record.data_scope, "scopes": record.scopes,
        "allowed_task_ids": record.allowed_task_ids,
        "created_at": record.created_at.isoformat(), "expires_at": record.expires_at.isoformat(),
        "revoked_at": record.revoked_at.isoformat() if record.revoked_at else None,
        "last_used_at": record.last_used_at.isoformat() if record.last_used_at else None,
    }


def owner_for_management(db: Session, user: User | Actor, identifier: str | None) -> User:
    owner_id = user.id
    if identifier:
        owner_id = db.scalar(select(ApiToken.created_by).where(ApiToken.id == identifier)) or ""
        if not owner_id or (owner_id != user.id and not as_actor(user).platform_access):
            raise ServiceError(404, "API_TOKEN_NOT_FOUND", "API令牌不存在。")
    owner = db.scalar(select(User).where(User.id == owner_id).with_for_update(read=True)
                      .execution_options(populate_existing=True))
    if owner is None or not owner.is_active:
        raise ServiceError(409, "API_TOKEN_OWNER_INACTIVE", "令牌所属账号已停用。")
    return owner


def validate_authorization(
    db: Session, owner: User, data_scope: str, scopes: list[str], allowed_task_ids: list[str],
) -> None:
    if data_scope not in {"personal", "platform"} or (data_scope == "platform" and owner.role != "admin"):
        raise ServiceError(403, "API_SCOPE_DENIED", "不能超过令牌所属账号的权限范围。")
    if not scopes or len(scopes) != len(set(scopes)) or "runs:read" not in scopes or not set(scopes) <= ALLOWED_SCOPES:
        raise ServiceError(422, "INVALID_API_SCOPES", "需要结果查询权限，且只能选择执行与查询权限。")
    if len(allowed_task_ids) > 500 or len(allowed_task_ids) != len(set(allowed_task_ids)):
        raise ServiceError(422, "INVALID_API_TASKS", "任务白名单不能重复，最多500项。")
    try:
        if any(str(UUID(identifier)) != identifier for identifier in allowed_task_ids):
            raise ValueError
    except (ValueError, TypeError, AttributeError):
        raise ServiceError(422, "INVALID_API_TASKS", "任务标识格式无效。") from None
    if not allowed_task_ids:
        return
    query = select(Task.id).where(Task.id.in_(allowed_task_ids),
                                  Task.configuration["_deleted_at"].as_string().is_(None))
    if data_scope == "personal":
        query = query.where(Task.created_by == owner.id)
    if set(db.scalars(query)) != set(allowed_task_ids):
        raise ServiceError(422, "API_TASKS_UNAVAILABLE", "白名单包含不可授权的任务，请重新选择。")


def save(
    db: Session, user: User | Actor, name: str, scopes: list[str], allowed_task_ids: list[str],
    data_scope: str, expires_in_days: int | None, now: datetime, identifier: str | None = None,
) -> tuple[ApiToken, str | None]:
    owner = owner_for_management(db, user, identifier)
    if not isinstance(name, str) or not name.strip() or len(name) > 80:
        raise ServiceError(422, "INVALID_API_TOKEN_NAME", "令牌名称需1至80个字符。")
    if expires_in_days is not None and (type(expires_in_days) is not int or not 1 <= expires_in_days <= 365):
        raise ServiceError(422, "INVALID_API_EXPIRY", "有效期需1至365天。")
    validate_authorization(db, owner, data_scope, scopes, allowed_task_ids)
    raw = None
    before = None
    if identifier:
        record = db.scalar(select(ApiToken).where(ApiToken.id == identifier).with_for_update()
                           .execution_options(populate_existing=True))
        if record is None:
            raise ServiceError(404, "API_TOKEN_NOT_FOUND", "API令牌不存在。")
        if record.revoked_at is not None:
            raise ServiceError(409, "API_TOKEN_REVOKED", "已撤销令牌不能重新启用。")
        before = authorization_snapshot(record)
    else:
        raw = "ajapi_" + secrets.token_urlsafe(32)
        record = ApiToken(created_by=owner.id, token_hash=digest(raw), prefix=raw[:14],
                          created_at=now, expires_at=now + timedelta(days=expires_in_days or 90))
    record.name, record.scopes = name.strip(), list(scopes)
    record.data_scope, record.allowed_task_ids = data_scope, list(allowed_task_ids)
    if expires_in_days is not None:
        record.expires_at = now + timedelta(days=expires_in_days)
    db.add(record)
    db.flush()
    audit(db, now, "api_token_updated" if identifier else "api_token_created", user.id, record.id,
          details=change_details(before, record))
    db.commit()
    return record, raw


def revoke(db: Session, identifier: str, user: User | Actor, now: datetime) -> ApiToken:
    owner_for_management(db, user, identifier)
    record = db.scalar(select(ApiToken).where(ApiToken.id == identifier).with_for_update()
                       .execution_options(populate_existing=True))
    if record is None:
        raise ServiceError(404, "API_TOKEN_NOT_FOUND", "API令牌不存在。")
    if record.revoked_at is None:
        before = authorization_snapshot(record)
        record.revoked_at = now
        audit(db, now, "api_token_revoked", user.id, record.id, details=change_details(before, record))
        db.commit()
    return record


def authenticate(
    db: Session, raw_token: str, now: datetime, scope: str, *, rate_limit: int = 120,
) -> tuple[ApiToken, User]:
    if not isinstance(raw_token, str) or TOKEN_PATTERN.fullmatch(raw_token) is None:
        raise ServiceError(401, "API_TOKEN_INVALID", "API令牌无效或已失效。")
    identity = db.execute(select(ApiToken.id, ApiToken.created_by).where(
        ApiToken.token_hash == digest(raw_token))).first()
    if identity is None:
        raise ServiceError(401, "API_TOKEN_INVALID", "API令牌无效或已失效。")
    user = db.scalar(select(User).where(User.id == identity.created_by, User.is_active.is_(True))
                     .with_for_update(read=True).execution_options(populate_existing=True))
    record = db.scalar(select(ApiToken).where(ApiToken.id == identity.id,
        ApiToken.token_hash == digest(raw_token), ApiToken.revoked_at.is_(None), ApiToken.expires_at > now)
        .with_for_update().execution_options(populate_existing=True))
    if (user is None or record is None or record.data_scope not in {"personal", "platform"}
            or (record.data_scope == "platform" and user.role != "admin")):
        raise ServiceError(401, "API_TOKEN_INVALID", "API令牌无效或已失效。")
    if scope not in ALLOWED_SCOPES or scope not in record.scopes:
        raise ServiceError(403, "API_SCOPE_DENIED", "令牌没有该操作权限。")
    if record.rate_window_started_at is None or now >= record.rate_window_started_at + timedelta(minutes=1):
        record.rate_window_started_at, record.rate_request_count = now, 0
    if record.rate_request_count >= rate_limit:
        raise ServiceError(429, "API_RATE_LIMITED", "调用过于频繁，请稍后重试。")
    record.rate_request_count += 1
    record.last_used_at = now
    return record, user
