"""真实PostgreSQL验证外部连接迁移的提交、回滚及连接复用。"""

import pytest
from alembic import command
from sqlalchemy import event, text

from autojobs.migration import migration_config
from autojobs.persistence.database import Database
from autojobs.settings import Settings


def test_migration_uses_supplied_connection_and_external_transaction(config: Settings) -> None:
    database = Database(config)
    try:
        with pytest.raises(RuntimeError, match="synthetic-rollback"):
            with database.engine.begin() as connection:
                configuration = migration_config(config)
                configuration.attributes["connection"] = connection
                backend = connection.scalar(text("SELECT pg_backend_pid()"))
                command.downgrade(configuration, "0002_platform")
                assert connection.in_transaction()
                assert connection.scalar(text("SELECT pg_backend_pid()")) == backend
                assert (
                    connection.scalar(text("SELECT version_num FROM alembic_version"))
                    == "0002_platform"
                )
                raise RuntimeError("synthetic-rollback")
        with database.engine.connect() as connection:
            assert (
                connection.scalar(text("SELECT version_num FROM alembic_version"))
                == "0004_account_ownership"
            )
        with database.engine.begin() as connection:
            configuration = migration_config(config)
            configuration.attributes["connection"] = connection
            command.downgrade(configuration, "0002_platform")
            assert connection.in_transaction()
        with database.engine.connect() as connection:
            assert (
                connection.scalar(text("SELECT version_num FROM alembic_version"))
                == "0002_platform"
            )
        with database.engine.begin() as connection:
            configuration = migration_config(config)
            configuration.attributes["connection"] = connection
            command.upgrade(configuration, "0004_account_ownership")
        with database.engine.connect() as connection:
            assert (
                connection.scalar(text("SELECT version_num FROM alembic_version"))
                == "0004_account_ownership"
            )
    finally:
        database.close()


def test_failed_upgrade_rolls_back_all_revisions_on_supplied_connection(config: Settings) -> None:
    database = Database(config)
    try:
        command.downgrade(migration_config(config), "0002_platform")
        observed = []

        def fail_account_revision(connection, cursor, statement, parameters, context, executemany):
            if "ALTER TABLE users ADD COLUMN role" in statement:
                observed.append("account-revision")
                raise RuntimeError("synthetic-account-failure")

        with pytest.raises(RuntimeError, match="synthetic-account-failure"):
            with database.engine.begin() as connection:
                event.listen(connection, "before_cursor_execute", fail_account_revision)
                configuration = migration_config(config)
                configuration.attributes["connection"] = connection
                command.upgrade(configuration, "0004_account_ownership")
        assert observed == ["account-revision"]
        with database.engine.connect() as connection:
            assert (
                connection.scalar(text("SELECT version_num FROM alembic_version"))
                == "0002_platform"
            )
            assert connection.scalar(text("SELECT to_regclass('mcp_tokens')")) is None
    finally:
        database.close()
