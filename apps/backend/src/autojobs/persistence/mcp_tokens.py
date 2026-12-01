"""MCP 访问令牌仅持久化摘要，与浏览器会话和执行端身份分开。"""

from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from autojobs.persistence.models import Base, new_id


class McpToken(Base):
    __tablename__ = "mcp_tokens"
    __table_args__ = (CheckConstraint("data_scope IN ('personal', 'platform')",
                                     name="ck_mcp_tokens_data_scope"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(String(80))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    prefix: Mapped[str] = mapped_column(String(16))
    profile: Mapped[str] = mapped_column(String(16))
    data_scope: Mapped[str] = mapped_column(String(16), default="personal", server_default="personal")
    scopes: Mapped[list[str]] = mapped_column(JSONB)
    created_by: Mapped[str] = mapped_column(ForeignKey("users.id"), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
