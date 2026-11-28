"""仅显式 CLI / 测试调用迁移，禁止服务启动隐式建表。"""

from alembic import context

from autojobs.persistence.database import Database
from autojobs.persistence.models import Base
from autojobs.settings import Settings

configuration = context.config
settings = configuration.attributes.get("settings") or Settings()  # type: ignore[call-arg]
database = Database(settings)
try:
    with database.engine.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=Base.metadata,
            version_table_schema=settings.database_schema,
        )
        with context.begin_transaction():
            context.run_migrations()
finally:
    database.close()
