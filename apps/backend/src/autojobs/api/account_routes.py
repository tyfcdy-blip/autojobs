"""浏览器平台管理员账号管理入口；MCP不暴露账号或令牌自举能力。"""

from typing import Annotated, Any, Literal

from autojobs_protocol.models import DeviceId
from fastapi import APIRouter, Query, Request
from pydantic import Field, SecretStr, field_validator
from sqlalchemy import func, select

from autojobs.api.models import BrowserModel
from autojobs.api.routes import DatabaseSession, PlatformAdmin, WritePlatformAdmin, instant
from autojobs.persistence.models import User
from autojobs.services import accounts, auth

router = APIRouter(prefix="/api/accounts")


class PasswordInput(BrowserModel):
    password: SecretStr = Field(min_length=12, max_length=128)

    @field_validator("password")
    @classmethod
    def valid_encoding(cls, value: SecretStr) -> SecretStr:
        try:
            value.get_secret_value().encode("utf-8")
        except UnicodeEncodeError:
            raise ValueError("密码必须是有效UTF-8文本") from None
        return value


class CreateAccount(PasswordInput):
    username: str = Field(min_length=3, max_length=32, pattern=r"^[a-z][a-z0-9_.-]{2,31}$")
    role: Literal["admin", "member"] = "member"


class ChangeAccount(BrowserModel):
    role: Literal["admin", "member"]
    is_active: bool


@router.get("")
def list_accounts(
    db: DatabaseSession, user: PlatformAdmin,
    page: Annotated[int, Query(ge=1, le=2147483647)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> dict[str, Any]:
    rows = db.scalars(select(User).order_by(User.created_at, User.id)
                       .offset((page - 1) * page_size).limit(page_size)).all()
    return {"items": [accounts.view(row) for row in rows],
            "total": db.scalar(select(func.count(User.id))), "page": page, "page_size": page_size}


@router.post("", status_code=201)
def create_account(
    body: CreateAccount, request: Request, db: DatabaseSession, user: WritePlatformAdmin,
) -> dict[str, Any]:
    return accounts.view(accounts.create(db, request.cookies[auth.COOKIE_NAME], body.username,
        body.password.get_secret_value(), body.role, instant(request)))


@router.put("/{account_id}")
def change_account(
    account_id: DeviceId, body: ChangeAccount, request: Request, db: DatabaseSession,
    user: WritePlatformAdmin,
) -> dict[str, Any]:
    return accounts.view(accounts.change(db, request.cookies[auth.COOKIE_NAME], account_id,
                                         body.role, body.is_active, instant(request)))


@router.post("/{account_id}/reset-password")
def reset_password(
    account_id: DeviceId, body: PasswordInput, request: Request, db: DatabaseSession,
    user: WritePlatformAdmin,
) -> dict[str, Any]:
    return accounts.view(accounts.reset_password(db, request.cookies[auth.COOKIE_NAME], account_id,
                                                 body.password.get_secret_value(), instant(request)))
