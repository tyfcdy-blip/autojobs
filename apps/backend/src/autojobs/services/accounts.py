"""平台账号管理；账号生命周期变更同时撤销访问凭据，不改任务和定时。"""

from datetime import datetime
from typing import Any

from sqlalchemy import select, text, update
from sqlalchemy.orm import Session

from autojobs.errors import ServiceError
from autojobs.persistence.api_tokens import ApiToken
from autojobs.persistence.mcp_tokens import McpToken
from autojobs.persistence.models import LoginSession, User
from autojobs.services import auth


def view(user: User) -> dict[str, Any]:
    return {"id": user.id, "username": user.username, "role": user.role,
            "is_active": user.is_active, "created_at": user.created_at.isoformat()}


def management_actor(db: Session, session_token: str, now: datetime) -> User:
    # 仅账号管理变更串行化。依赖层对此路径不预先持有用户共享锁，避免双管理员
    # 同时修改对方时在升级行锁上死锁；获取管理锁后重新验证原会话和实时角色。
    db.execute(text("SELECT pg_advisory_xact_lock(1096110666, 1)"))
    actor = auth.authenticate(db, session_token, now)
    if actor.role != "admin":
        raise ServiceError(403, "PLATFORM_ACCESS_REQUIRED", "此操作需要平台管理员权限。")
    return actor


def create(
    db: Session, session_token: str, username: str, password: str, role: str, now: datetime,
) -> User:
    actor = management_actor(db, session_token, now)
    return auth.create_account(db, username, password, now, role=role, actor_id=actor.id)


def locked_account(db: Session, identifier: str) -> User:
    account = db.scalar(select(User).where(User.id == identifier).with_for_update()
                        .execution_options(populate_existing=True))
    if account is None:
        raise ServiceError(404, "ACCOUNT_NOT_FOUND", "账号不存在。")
    return account


def revoke_access(db: Session, identifier: str, now: datetime) -> None:
    # 所有鉴权均按用户→令牌顺序加锁；用户变更提交后不能再提交旧授权写操作。
    db.execute(update(LoginSession).where(LoginSession.user_id == identifier,
        LoginSession.revoked_at.is_(None)).values(revoked_at=now))
    db.execute(update(McpToken).where(McpToken.created_by == identifier,
        McpToken.revoked_at.is_(None)).values(revoked_at=now))
    db.execute(update(ApiToken).where(ApiToken.created_by == identifier,
        ApiToken.revoked_at.is_(None)).values(revoked_at=now))


def change(
    db: Session, session_token: str, identifier: str, role: str, is_active: bool, now: datetime,
) -> User:
    actor = management_actor(db, session_token, now)
    if role not in {"admin", "member"} or type(is_active) is not bool:
        raise ServiceError(422, "INVALID_ACCOUNT", "账号角色或状态无效。")
    account = locked_account(db, identifier)
    if account.id == actor.id and (role != "admin" or not is_active):
        raise ServiceError(409, "SELF_ACCOUNT_CHANGE_FORBIDDEN", "不能停用自己或降低自己的管理员角色。")
    if account.role == "admin" and account.is_active and (role != "admin" or not is_active):
        other_admin = db.scalar(select(User.id).where(User.id != account.id,
            User.role == "admin", User.is_active.is_(True)).limit(1))
        if other_admin is None:
            raise ServiceError(409, "LAST_ADMIN_REQUIRED", "至少需要保留一个可用的管理员账号。")
    if account.role != role or account.is_active != is_active:
        account.role, account.is_active = role, is_active
        revoke_access(db, account.id, now)
        auth.audit(db, now, "account_updated", actor.id, account.id)
        db.commit()
    return account


def reset_password(
    db: Session, session_token: str, identifier: str, password: str, now: datetime,
) -> User:
    actor = management_actor(db, session_token, now)
    account = locked_account(db, identifier)
    auth.validate_account_password(account.username, password)
    account.password_hash = auth.PASSWORD_HASHER.hash(password)
    revoke_access(db, account.id, now)
    auth.audit(db, now, "account_password_reset", actor.id, account.id)
    db.commit()
    return account
