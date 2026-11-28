"""设备级公共 CA 信任；不修改系统证书库，也不放宽 TLS 校验。"""

from __future__ import annotations

import re
import ssl
from pathlib import Path

from autojobs_agent.cloud.errors import CloudError

MAX_CA_PEM_BYTES = 16_384
_CERTIFICATE = re.compile(
    r"-----BEGIN CERTIFICATE-----\r?\n[A-Za-z0-9+/=\r\n]+-----END CERTIFICATE-----"
)


def ca_context(ca_pem: str) -> ssl.SSLContext:
    """只接受完整 CA 证书，私钥、附加文本及非 CA 证书一律拒绝。"""
    try:
        if not 0 < len(ca_pem.encode("ascii")) <= MAX_CA_PEM_BYTES:
            raise ValueError
        certificates = _CERTIFICATE.findall(ca_pem)
        if not certificates or _CERTIFICATE.sub("", ca_pem).strip():
            raise ValueError
        context = ssl.create_default_context(cadata=ca_pem)
        authorities = set(context.get_ca_certs(binary_form=True))
        if any(ssl.PEM_cert_to_DER_cert(cert) not in authorities for cert in certificates):
            raise ValueError
        return context
    except (UnicodeError, ValueError, ssl.SSLError):
        raise ValueError("CA 文件必须只包含有效的公共 PEM CA 证书，且不超过 16 KiB。") from None


def validate_ca_pem(ca_pem: str | None) -> str | None:
    if ca_pem is not None:
        ca_context(ca_pem)
    return ca_pem


def read_ca_file(path: Path | None) -> str | None:
    if path is None:
        return None
    try:
        with path.open("rb") as certificate_file:
            contents = certificate_file.read(MAX_CA_PEM_BYTES + 1)
        return validate_ca_pem(contents.decode("ascii"))
    except (OSError, UnicodeError, ValueError):
        raise CloudError("INVALID_CA_FILE", "无法读取公共 CA 证书；请选择不含私钥、大小不超过 16 KiB 的有效 PEM CA 文件。") from None


def certificate_verification_failed(error: BaseException) -> bool:
    # HTTPX/httpcore 包装底层 TLS 异常；只识别类型，不暴露原始 URL 或认证信息。
    inspected: set[int] = set()
    current: BaseException | None = error
    while current is not None and id(current) not in inspected:
        inspected.add(id(current))
        if isinstance(current, ssl.SSLCertVerificationError):
            return True
        current = current.__cause__ or current.__context__
    return False


def certificate_error() -> CloudError:
    return CloudError("TLS_CERTIFICATE_INVALID", "中台证书验证失败；请核对中台地址、配对时使用的 CA 证书和电脑时间，未关闭证书验证。")
