"""显式连接工厂；建表只由迁移命令完成。"""

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from autojobs.settings import Settings


class Database:
    def __init__(self, settings: Settings) -> None:
        self.engine: Engine = create_engine(
            settings.database_url.get_secret_value(),
            pool_pre_ping=True,
            pool_size=5,
            max_overflow=5,
            pool_timeout=5,
            connect_args={
                "connect_timeout": 5,
                "options": f"-c statement_timeout=10000 -c lock_timeout=5000 "
                f"-c search_path={settings.database_schema}",
            },
            hide_parameters=True,
        )
        self.sessions = sessionmaker(self.engine, class_=Session, expire_on_commit=False)

    def close(self) -> None:
        self.engine.dispose()
