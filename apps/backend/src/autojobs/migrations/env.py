"""仅显式 CLI / 测试调用迁移，禁止服务启动隐式建表。"""

from alembic import context
from sqlalchemy import Connection

from autojobs.persistence.database import Database
from autojobs.persistence.models import Base
from autojobs.settings import Settings

configuration = context.config
settings = configuration.attributes.get("settings") or Settings()  # type: ignore[call-arg]


def migrate_connection(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=Base.metadata,
        version_table_schema=settings.database_schema,
    )
    with context.begin_transaction():
        context.run_migrations()


provided_connection = configuration.attributes.get("connection")
if provided_connection is not None:
    # 升级器已在此连接校验数据库身份；事务提交与回滚继续由调用方负责。
    migrate_connection(provided_connection)
else:
    database = Database(settings)
    try:
        with database.engine.connect() as connection:
            migrate_connection(connection)
    finally:
        database.close()
