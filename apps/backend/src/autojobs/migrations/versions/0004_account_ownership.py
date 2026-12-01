"""账号角色和账号级任务归属；只按可确认的创建审计补历史归属。"""

import sqlalchemy as sa
from alembic import op

revision = "0004_account_ownership"
down_revision = "0003_mcp_tokens"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("users", sa.Column("role", sa.String(16), nullable=False, server_default="admin"))
    op.add_column("users", sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()))
    op.create_check_constraint("ck_users_role", "users", "role IN ('admin', 'member')")
    op.add_column("tasks", sa.Column("created_by", sa.String(36), nullable=True))
    op.create_foreign_key("fk_tasks_created_by", "tasks", "users", ["created_by"], ["id"])
    op.create_index("ix_tasks_created_by", "tasks", ["created_by"])
    # 创建与后续保存使用同一审计事件，仅采用时间精确一致且唯一账号的可核验记录。
    # 缺失或冲突保持NULL，由平台管理员管理，不能把最近修改人冒充创建人。
    op.execute(sa.text("""
        UPDATE tasks AS task SET created_by = evidence.actor_id
        FROM (
            SELECT task.id, min(event.actor_id) AS actor_id
            FROM tasks AS task JOIN audit_events AS event
              ON event.target_id = task.id AND event.action = 'task_saved'
             AND event.occurred_at = task.created_at
            JOIN users AS account ON account.id = event.actor_id
            GROUP BY task.id HAVING count(DISTINCT event.actor_id) = 1
        ) AS evidence WHERE task.id = evidence.id
    """))
    op.add_column("mcp_tokens", sa.Column("data_scope", sa.String(16), nullable=False,
                                         server_default="personal"))
    op.execute(sa.text("UPDATE mcp_tokens SET data_scope = 'platform' WHERE profile = 'admin'"))
    op.create_check_constraint("ck_mcp_tokens_data_scope", "mcp_tokens",
                               "data_scope IN ('personal', 'platform')")


def downgrade() -> None:
    # 旧版不具备个人隔离，非管理员账号或任何有效令牌存在时拒绝降级扩大权限。
    connection = op.get_bind()
    unsafe = connection.execute(sa.text("""
        SELECT EXISTS(SELECT 1 FROM users WHERE role <> 'admin' OR NOT is_active)
          OR EXISTS(SELECT 1 FROM mcp_tokens WHERE revoked_at IS NULL AND expires_at > now())
    """)).scalar_one()
    if unsafe:
        raise RuntimeError("存在普通/停用账号或有效MCP令牌，禁止降级到无隔离版本。")
    op.drop_constraint("ck_mcp_tokens_data_scope", "mcp_tokens", type_="check")
    op.drop_column("mcp_tokens", "data_scope")
    op.drop_index("ix_tasks_created_by", table_name="tasks")
    op.drop_constraint("fk_tasks_created_by", "tasks", type_="foreignkey")
    op.drop_column("tasks", "created_by")
    op.drop_constraint("ck_users_role", "users", type_="check")
    op.drop_column("users", "is_active")
    op.drop_column("users", "role")
