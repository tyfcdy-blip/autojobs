"""新增HTTP凭据及调用关联，历史任务、执行与MCP身份保持。"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0005_external_api"
down_revision = "0004_account_ownership"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("audit_events", sa.Column("details", postgresql.JSONB(), nullable=True))
    op.create_table(
        "api_tokens",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("prefix", sa.String(16), nullable=False),
        sa.Column("created_by", sa.String(36), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("data_scope", sa.String(16), nullable=False),
        sa.Column("scopes", postgresql.JSONB(), nullable=False),
        sa.Column("allowed_task_ids", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        sa.Column("last_used_at", sa.DateTime(timezone=True)),
        sa.Column("rate_window_started_at", sa.DateTime(timezone=True)),
        sa.Column("rate_request_count", sa.Integer(), nullable=False, server_default="0"),
        sa.CheckConstraint("data_scope IN ('personal', 'platform')", name="ck_api_tokens_data_scope"),
    )
    op.create_index("ix_api_tokens_created_by", "api_tokens", ["created_by"])
    op.create_index("ix_api_tokens_expires_at", "api_tokens", ["expires_at"])
    op.add_column("runs", sa.Column("api_token_id", sa.String(36), nullable=True))
    op.add_column("runs", sa.Column("external_request_id", sa.String(128), nullable=True))
    op.create_foreign_key("fk_runs_api_token_id", "runs", "api_tokens", ["api_token_id"], ["id"])
    op.create_index("ix_runs_api_token_id", "runs", ["api_token_id"])
    op.create_unique_constraint("uq_runs_api_request", "runs", ["api_token_id", "external_request_id"])


def downgrade() -> None:
    connection = op.get_bind()
    if connection.execute(sa.text("""SELECT EXISTS(SELECT 1 FROM api_tokens)
        OR EXISTS(SELECT 1 FROM runs WHERE api_token_id IS NOT NULL
                  OR external_request_id IS NOT NULL OR source IN ('api', 'mcp'))""")).scalar_one():
        raise RuntimeError("存在API令牌或API/MCP来源记录，禁止降级删除授权或破坏来源兼容。")
    op.drop_constraint("uq_runs_api_request", "runs", type_="unique")
    op.drop_index("ix_runs_api_token_id", table_name="runs")
    op.drop_constraint("fk_runs_api_token_id", "runs", type_="foreignkey")
    op.drop_column("runs", "external_request_id")
    op.drop_column("runs", "api_token_id")
    op.drop_table("api_tokens")
    op.drop_column("audit_events", "details")
