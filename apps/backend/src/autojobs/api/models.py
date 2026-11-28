"""浏览器输入；设备协议直接复用 autojobs_protocol。"""

from autojobs_protocol.models import plain_text
from pydantic import BaseModel, ConfigDict, Field, field_validator


class BrowserModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class LoginRequest(BrowserModel):
    username: str = Field(min_length=3, max_length=32, pattern=r"^[a-z][a-z0-9_.-]{2,31}$")
    password: str = Field(min_length=1, max_length=128)

    @field_validator("password")
    @classmethod
    def valid_password_encoding(cls, value: str) -> str:
        try:
            value.encode("utf-8")
        except UnicodeEncodeError:
            raise ValueError("密码必须是有效 UTF-8 文本") from None
        return value


class PairingRequest(BrowserModel):
    name: str = Field(min_length=1, max_length=80)

    @field_validator("name", mode="before")
    @classmethod
    def trim_name(cls, value: object) -> object:
        return value.strip() if isinstance(value, str) else value

    _plain = field_validator("name")(plain_text)


class EmptyRequest(BrowserModel):
    pass
