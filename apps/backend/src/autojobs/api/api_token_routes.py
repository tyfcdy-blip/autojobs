"""网页签发与修改HTTP令牌；外部API和MCP均不能自签凭据。"""

from typing import Annotated, Any, Literal

from autojobs_protocol.models import DeviceId, plain_text
from fastapi import APIRouter, Query, Request
from pydantic import Field, field_validator
from sqlalchemy import func, select

from autojobs.api.models import BrowserModel, EmptyRequest
from autojobs.api.routes import Admin, DatabaseSession, WriteAdmin, instant
from autojobs.persistence.api_tokens import ApiToken
from autojobs.persistence.models import User
from autojobs.services import api_tokens

router = APIRouter(prefix="/api/api-tokens")


def default_scopes() -> list[Literal["runs:read", "runs:execute"]]:
    return ["runs:read", "runs:execute"]


class TokenInput(BrowserModel):
    name: str = Field(min_length=1, max_length=80)
    scopes: list[Literal["runs:read", "runs:execute"]] = Field(
        default_factory=default_scopes, min_length=1, max_length=2)
    allowed_task_ids: list[DeviceId] = Field(default_factory=list, max_length=500)
    data_scope: Literal["personal", "platform"] = "personal"
    expires_in_days: int | None = Field(default=None, ge=1, le=365, strict=True)

    _name = field_validator("name")(plain_text)


@router.get("")
def list_tokens(
    db: DatabaseSession, user: Admin,
    page: Annotated[int, Query(ge=1, le=2147483647)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> dict[str, Any]:
    visible = [] if user.platform_access else [ApiToken.created_by == user.id]
    query = select(ApiToken, User.username).join(User, User.id == ApiToken.created_by).where(*visible)
    records = db.execute(query.order_by(ApiToken.created_at.desc(), ApiToken.id)
                         .offset((page - 1) * page_size).limit(page_size)).all()
    return {"items": [api_tokens.view(record, username) for record, username in records],
            "total": db.scalar(select(func.count(ApiToken.id)).where(*visible)),
            "page": page, "page_size": page_size}


@router.post("", status_code=201)
def create_token(
    body: TokenInput, request: Request, db: DatabaseSession, user: WriteAdmin,
) -> dict[str, Any]:
    record, raw = api_tokens.save(db, user, body.name, list(body.scopes), body.allowed_task_ids,
        body.data_scope, body.expires_in_days, instant(request))
    return {"token": raw, "record": api_tokens.view(record, user.username)}


@router.put("/{token_id}")
def edit_token(
    token_id: DeviceId, body: TokenInput, request: Request, db: DatabaseSession, user: WriteAdmin,
) -> dict[str, Any]:
    record, _ = api_tokens.save(db, user, body.name, list(body.scopes), body.allowed_task_ids,
        body.data_scope, body.expires_in_days, instant(request), token_id)
    username = db.scalar(select(User.username).where(User.id == record.created_by))
    return api_tokens.view(record, username)


@router.post("/{token_id}/revoke")
def revoke_token(
    token_id: DeviceId, body: EmptyRequest, request: Request, db: DatabaseSession, user: WriteAdmin,
) -> dict[str, Any]:
    record = api_tokens.revoke(db, token_id, user, instant(request))
    username = db.scalar(select(User.username).where(User.id == record.created_by))
    return api_tokens.view(record, username)
