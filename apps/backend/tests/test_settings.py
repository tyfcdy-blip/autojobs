import pytest
from pydantic import SecretStr, ValidationError

from autojobs.settings import Settings

URL = SecretStr("postgresql+psycopg://example.invalid/test")


def test_production_defaults_require_secure_cookie() -> None:
    settings = Settings(database_url=URL)
    assert settings.secure_cookies


@pytest.mark.parametrize(
    "overrides",
    [
        {"database_url": SecretStr("sqlite:///test")},
        {"database_schema": "public;drop table users"},
        {"allowed_origins": ["http://example.invalid"]},
        {"allowed_origins": ["https://example.invalid/path"]},
        {"allowed_origins": ["https://:password@example.invalid"]},
        {"allowed_origins": ["https://example.invalid:70000"]},
        {"allowed_origins": ["https://example.invalid:abc"]},
        {"allowed_origins": ["https://example.invalid"], "secure_cookies": False},
        {"heartbeat_interval_seconds": 60, "offline_after_seconds": 60},
    ],
)
def test_invalid_config_rejected(overrides: dict) -> None:
    with pytest.raises(ValidationError):
        Settings(**{"database_url": URL, **overrides})
