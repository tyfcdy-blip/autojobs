"""Opaque 会话与数据库限流，不记录任何明文秘密。"""

import hashlib
import hmac
import re
import secrets
from datetime import datetime, timedelta
from typing import Any

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from sqlalchemy import select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from autojobs.errors import ServiceError
from autojobs.persistence.models import AuditEvent, LoginBucket, LoginSession, User
from autojobs.settings import Settings

PASSWORD_HASHER = PasswordHasher()
# 有效的随机哑哈希，只用于未知账号的等价验证工作，不是可登录账号。
DUMMY_HASH = PASSWORD_HASHER.hash(secrets.token_urlsafe(32))
COOKIE_NAME = "autojobs_session"


def digest(secret: str) -> str:
    return hashlib.sha256(secret.encode("utf-8")).hexdigest()


def csrf_for(token: str) -> str:
    return digest("autojobs-csrf:" + token)


def audit(
    db: Session,
    now: datetime,
    action: str,
    actor_id: str | None = None,
    target_id: str | None = None,
    *,
    details: dict[str, Any] | None = None,
) -> None:
    db.add(AuditEvent(occurred_at=now, actor_id=actor_id, action=action, target_id=target_id,
                      details=details))


def validate_account_password(username: str, password: str) -> None:
    try:
        password.encode("utf-8")
    except UnicodeEncodeError:
        raise ServiceError(422, "INVALID_ACCOUNT", "密码必须是有效 UTF-8 文本。") from None
    if not re.fullmatch(r"[a-z][a-z0-9_.-]{2,31}", username) or not 12 <= len(password) <= 128:
        raise ServiceError(422, "INVALID_ACCOUNT", "账号格式无效或密码长度不在12–128字符之间。")


def create_account(
    db: Session, username: str, password: str, now: datetime, *, role: str = "member",
    actor_id: str | None = None,
) -> User:
    validate_account_password(username, password)
    if role not in {"admin", "member"}:
        raise ServiceError(422, "INVALID_ACCOUNT", "账号角色无效。")
    user = User(username=username, password_hash=PASSWORD_HASHER.hash(password), created_at=now,
                role=role, is_active=True)
    db.add(user)
    try:
        db.flush()
        audit(db, now, "admin_created" if role == "admin" else "account_created",
              actor_id=actor_id or user.id, target_id=user.id)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ServiceError(409, "ACCOUNT_EXISTS", "账号已存在。") from None
    return user


def create_admin(db: Session, username: str, password: str, now: datetime) -> User:
    return create_account(db, username, password, now, role="admin")


def login(
    db: Session,
    settings: Settings,
    now: datetime,
    *,
    username: str,
    password: str,
    client_key: str,
    old_token: str | None,
) -> tuple[User, str]:
    key = digest(client_key)
    db.execute(
        insert(LoginBucket).values(key=key, window_start=now, attempts=0).on_conflict_do_nothing()
    )
    bucket = db.execute(
        select(LoginBucket).where(LoginBucket.key == key).with_for_update()
    ).scalar_one()
    if now >= bucket.window_start + timedelta(seconds=settings.login_window_seconds):
        bucket.attempts, bucket.window_start = 0, now
    if bucket.attempts >= settings.login_limit:
        db.rollback()
        raise ServiceError(429, "LOGIN_LIMITED", "登录尝试过于频繁，请稍后重试。")
    bucket.attempts += 1
    user = db.execute(select(User).where(User.username == username)
                      .with_for_update(read=True)).scalar_one_or_none()
    valid: bool
    try:
        valid = PASSWORD_HASHER.verify(user.password_hash if user else DUMMY_HASH, password)
    except (VerificationError, InvalidHashError):
        valid = False
    if user is None or not valid or not user.is_active:
        audit(db, now, "login_failed")
        db.commit()
        raise ServiceError(401, "LOGIN_FAILED", "账号或密码不正确。")
    if old_token:
        db.execute(
            update(LoginSession)
            .where(LoginSession.token_hash == digest(old_token))
            .values(revoked_at=now)
        )
    token = secrets.token_urlsafe(32)
    db.add(
        LoginSession(
            token_hash=digest(token),
            user_id=user.id,
            expires_at=now + timedelta(seconds=settings.session_seconds),
        )
    )
    audit(db, now, "login", actor_id=user.id)
    db.commit()
    return user, token


def authenticate(db: Session, token: str | None, now: datetime, *, lock: bool = True) -> User:
    if not token or not re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
        raise ServiceError(401, "SESSION_REQUIRED", "请登录后继续。")
    query = (select(User)
        .join(LoginSession)
        .where(
            LoginSession.token_hash == digest(token),
            LoginSession.revoked_at.is_(None),
            LoginSession.expires_at > now,
            User.is_active.is_(True),
        )
    )
    if lock:
        query = query.with_for_update(read=True, of=User)
    result = db.execute(query.execution_options(populate_existing=True)).scalar_one_or_none()
    if result is None:
        raise ServiceError(401, "SESSION_REQUIRED", "登录已失效，请重新登录。")
    if lock:
        # READ COMMITTED下JOIN查询等待用户锁后，PostgreSQL可能只重验用户行，
        # 仍使用语句开始时的会话快照。必须在取得用户锁后用新语句检查撤销状态，
        # 防止密码重置/角色变更已提交，而等待中的旧Cookie仍被放行。
        current_session = db.scalar(select(LoginSession.token_hash).where(
            LoginSession.token_hash == digest(token), LoginSession.user_id == result.id,
            LoginSession.revoked_at.is_(None), LoginSession.expires_at > now,
        ))
        if current_session is None:
            raise ServiceError(401, "SESSION_REQUIRED", "登录已失效，请重新登录。")
    return result


def require_csrf(token: str, header: str | None) -> None:
    if (
        not header
        or not re.fullmatch(r"[a-f0-9]{64}", header)
        or not hmac.compare_digest(csrf_for(token), header)
    ):
        raise ServiceError(403, "CSRF_REJECTED", "请求校验失败，请刷新页面。")


def logout(db: Session, user: User, token: str, now: datetime) -> None:
    db.execute(
        update(LoginSession).where(LoginSession.token_hash == digest(token)).values(revoked_at=now)
    )
    audit(db, now, "logout", actor_id=user.id)
    db.commit()
