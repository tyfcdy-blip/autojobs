"""提供显式迁移入口；生产回退前必须备份，downgrade 会删除本版表。"""

from pathlib import Path

from alembic import command
from alembic.config import Config

from autojobs.settings import Settings


def migration_config(settings: Settings) -> Config:
    config = Config()
    config.set_main_option("script_location", str(Path(__file__).parent / "migrations"))
    config.attributes["settings"] = settings
    return config


def upgrade(settings: Settings) -> None:
    command.upgrade(migration_config(settings), "head")
