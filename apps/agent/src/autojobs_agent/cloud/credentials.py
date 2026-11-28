"""设备身份和序号一起受当前 Windows 用户 DPAPI 保护。"""

from __future__ import annotations

import os
import tempfile
from pathlib import Path

import pywintypes
import win32crypt
from autojobs_protocol.models import MAX_SEQUENCE, ProtocolModel, RegisterResponse
from pydantic import Field, ValidationError, field_validator

from autojobs_agent.cloud.errors import CloudError
from autojobs_agent.cloud.origin import server_origin
from autojobs_agent.cloud.tls import validate_ca_pem
from autojobs_agent.contracts import ProtocolError, require_plain_path
from autojobs_agent.windows.files import snapshot_lock

REGISTRATION_FILE = "registration.dpapi"
_UI_FORBIDDEN = 1


class Registration(ProtocolModel):
    server_url: str
    identity: RegisterResponse = Field(repr=False)
    sequence: int = Field(default=0, ge=0, le=MAX_SEQUENCE)
    ca_pem: str | None = Field(default=None, repr=False)

    _origin = field_validator("server_url")(server_origin)
    _ca = field_validator("ca_pem")(validate_ca_pem)


class CredentialStore:
    def __init__(self, state_dir: Path) -> None:
        self.state_dir = require_plain_path(state_dir)

    @property
    def path(self) -> Path:
        with snapshot_lock(self.state_dir / REGISTRATION_FILE):
            return require_plain_path(self.state_dir / REGISTRATION_FILE)

    def exists(self) -> bool:
        return self.path.exists()

    def load(self) -> Registration:
        try:
            with snapshot_lock(self.state_dir / REGISTRATION_FILE):
                with self.path.open("rb") as stream:
                    ciphertext = stream.read(65_537)
            if len(ciphertext) > 65_536:
                raise ValueError
            _, plaintext = win32crypt.CryptUnprotectData(ciphertext, None, None, None, _UI_FORBIDDEN)
            return Registration.model_validate_json(plaintext)
        except (OSError, ValueError, ValidationError, pywintypes.error, ProtocolError):
            raise CloudError("CREDENTIAL_READ_FAILED", "设备凭据无法读取；请使用配对时的 Windows 账号并检查本地文件，原记录未清除。") from None

    def save(self, registration: Registration, *, create: bool = False) -> None:
        temporary: Path | None = None
        try:
            target = self.path
            if create and target.exists():
                raise CloudError("ALREADY_PAIRED", "此状态目录已有设备配对，不能覆盖；请先核实中台设备记录。")
            self.state_dir.mkdir(parents=True, exist_ok=True)
            # 无专用 CA 的设备沿用旧 JSON 形状，允许旧版执行端读取原有身份。
            excluded = {"ca_pem"} if registration.ca_pem is None else None
            ciphertext = win32crypt.CryptProtectData(
                registration.model_dump_json(exclude=excluded).encode("utf-8"), "Autojobs device registration",
                None, None, None, _UI_FORBIDDEN,
            )
            descriptor, name = tempfile.mkstemp(prefix=".registration-", suffix=".tmp", dir=self.state_dir)
            temporary = Path(name)
            with os.fdopen(descriptor, "wb") as stream:
                stream.write(ciphertext)
                stream.flush()
                os.fsync(stream.fileno())
            with snapshot_lock(target):
                require_plain_path(target)
                # Windows rename 不替换已有目标；配对也持有机器锁，避免另一进程重配。
                if create:
                    os.rename(temporary, target)
                else:
                    os.replace(temporary, target)
        except (OSError, ValueError, pywintypes.error, ProtocolError):
            raise CloudError("CREDENTIAL_WRITE_FAILED", "设备凭据或序号写入失败，未发送新心跳；请检查状态目录权限和磁盘。") from None
        finally:
            if temporary is not None:
                try:
                    temporary.unlink(missing_ok=True)
                except OSError:
                    raise CloudError("CREDENTIAL_CLEANUP_FAILED", "凭据临时文件清理失败；文件仅含 DPAPI 密文，请检查目录权限后核实配对状态。") from None
