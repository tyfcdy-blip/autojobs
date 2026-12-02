"""配置边界；只允许 PostgreSQL，开发明文 Cookie 仅适用于 loopback。"""

from urllib.parse import urlsplit

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="AUTOJOBS_", extra="ignore")
    database_url: SecretStr
    database_schema: str = Field(default="public", pattern=r"^[a-z][a-z0-9_]{0,62}$")
    allowed_origins: list[str] = Field(
        default_factory=lambda: ["http://127.0.0.1:5173", "http://localhost:5173"]
    )
    secure_cookies: bool = True
    heartbeat_interval_seconds: int = Field(default=15, ge=1, le=300)
    offline_after_seconds: int = Field(default=60, ge=2, le=3600)
    session_seconds: int = Field(default=43200, ge=60, le=86400)
    pairing_seconds: int = Field(default=600, ge=1, le=3600)
    login_limit: int = Field(default=10, ge=1, le=100)
    login_window_seconds: int = Field(default=60, ge=1, le=3600)
    notification_key: SecretStr | None = None
    control_interval_seconds: float = Field(default=2, ge=0.1, le=60)
    environment_timeout_seconds: int = Field(default=900, ge=10, le=7200)
    api_rate_limit_per_minute: int = Field(default=120, ge=1, le=10000)
    api_max_pending_runs: int = Field(default=20, ge=1, le=1000)

    @field_validator("database_url")
    @classmethod
    def postgres_only(cls, value: SecretStr) -> SecretStr:
        if not value.get_secret_value().startswith("postgresql+psycopg://"):
            raise ValueError("需要 PostgreSQL psycopg 数据库连接")
        return value

    @field_validator("allowed_origins")
    @classmethod
    def origins(cls, values: list[str]) -> list[str]:
        if not values:
            raise ValueError("至少配置一个中台来源")
        for value in values:
            parsed = urlsplit(value)
            if (
                parsed.scheme not in {"http", "https"}
                or not parsed.hostname
                or parsed.path
                or parsed.query
                or parsed.fragment
                or parsed.username is not None
                or parsed.password is not None
            ):
                raise ValueError("中台来源必须是完整 HTTP(S) origin")
            if parsed.port is not None and not 1 <= parsed.port <= 65535:
                raise ValueError("中台来源端口不合法")
            if parsed.scheme == "http" and parsed.hostname not in {"127.0.0.1", "localhost", "::1"}:
                raise ValueError("非 loopback 来源必须使用 HTTPS")
        return values

    @model_validator(mode="after")
    def coherent(self) -> "Settings":
        if self.offline_after_seconds <= self.heartbeat_interval_seconds:
            raise ValueError("失联阈值必须大于心跳间隔")
        if not self.secure_cookies and any(
            urlsplit(origin).hostname not in {"127.0.0.1", "localhost", "::1"}
            for origin in self.allowed_origins
        ):
            raise ValueError("明文 Cookie 仅用于 loopback 开发")
        return self
