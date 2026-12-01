"""仅新增 MCP 令牌表；保留全部账号、设备、任务和通知配置。"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0003_mcp_tokens"
down_revision = "0002_platform"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "mcp_tokens",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("prefix", sa.String(16), nullable=False),
        sa.Column("profile", sa.String(16), nullable=False),
        sa.Column("scopes", postgresql.JSONB(), nullable=False),
        sa.Column("created_by", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        sa.Column("last_used_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_mcp_tokens_created_by", "mcp_tokens", ["created_by"])
    op.create_index("ix_mcp_tokens_expires_at", "mcp_tokens", ["expires_at"])


def downgrade() -> None:
    # 回退仅移除本版令牌；先保留备份，既有业务表不参与 downgrade。
    op.drop_table("mcp_tokens")
