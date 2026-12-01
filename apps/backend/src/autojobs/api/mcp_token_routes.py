"""浏览器账号管理本人令牌，平台管理员可管理全部；MCP不能自签令牌。"""

from typing import Annotated, Any, Literal

from autojobs_protocol.models import DeviceId, plain_text
from fastapi import APIRouter, Query, Request
from pydantic import Field, field_validator
from sqlalchemy import func, select

from autojobs.api.models import BrowserModel, EmptyRequest
from autojobs.api.routes import Admin, DatabaseSession, WriteAdmin, instant
from autojobs.persistence.mcp_tokens import McpToken
from autojobs.persistence.models import User
from autojobs.services import mcp_tokens

router = APIRouter(prefix="/api/mcp-tokens")


class CreateToken(BrowserModel):
    name: str = Field(min_length=1, max_length=80)
    profile: Literal["readonly", "operator", "admin"] = "operator"
    expires_in_days: int = Field(default=90, ge=1, le=365)
    data_scope: Literal["personal", "platform"] | None = None

    _name = field_validator("name")(plain_text)


@router.get("")
def list_tokens(
    db: DatabaseSession, user: Admin,
    page: Annotated[int, Query(ge=1, le=2147483647)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> dict[str, Any]:
    query = select(McpToken, User.username).join(User, User.id == McpToken.created_by)
    count = select(func.count(McpToken.id))
    if not user.platform_access:
        query = query.where(McpToken.created_by == user.id)
        count = count.where(McpToken.created_by == user.id)
    records = db.execute(query.order_by(McpToken.created_at.desc(), McpToken.id)
                         .offset((page - 1) * page_size).limit(page_size)).all()
    return {"items": [mcp_tokens.view(record, username) for record, username in records],
            "total": db.scalar(count), "page": page, "page_size": page_size}


@router.post("", status_code=201)
def create_token(
    body: CreateToken, request: Request, db: DatabaseSession, user: WriteAdmin,
) -> dict[str, Any]:
    return mcp_tokens.create(db, user, body.name, body.profile, body.expires_in_days, instant(request),
                             data_scope=body.data_scope)


@router.post("/{token_id}/revoke")
def revoke_token(
    token_id: DeviceId, body: EmptyRequest, request: Request, db: DatabaseSession, user: WriteAdmin,
) -> dict[str, Any]:
    record = mcp_tokens.revoke(db, token_id, user, instant(request))
    username = db.scalar(select(User.username).where(User.id == record.created_by))
    return mcp_tokens.view(record, username)
