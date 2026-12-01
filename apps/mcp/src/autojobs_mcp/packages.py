"""远程上传的有界解码与共享包校验；从不读取服务器文件路径。"""

import base64
import binascii
import io
import re
import zipfile

from autojobs_protocol.artifacts import (
    MAX_PACKAGE_BYTES,
    PackageError,
    make_script_package,
    relative_file,
    validate_package,
)
from mcp.server.mcpserver.exceptions import ToolError

MAX_BASE64_CHARACTERS = 4 * ((MAX_PACKAGE_BYTES + 2) // 3)


def decode_package(filename: str, content_base64: str) -> tuple[bytes, str]:
    """返回可直接上传的原始内容与 MIME；不执行、导入或落盘上传代码。"""
    try:
        relative_file(filename)
        if "/" in filename or len(filename) > 200 or _sensitive_name(filename):
            raise ValueError
        suffix = filename.rsplit(".", 1)[-1].lower()
        if suffix not in {"py", "zip"}:
            raise ValueError
        if not 0 < len(content_base64) <= MAX_BASE64_CHARACTERS:
            raise ValueError
        payload = base64.b64decode(content_base64, validate=True)
        if not 0 < len(payload) <= MAX_PACKAGE_BYTES:
            raise ValueError
        # Canonical base64 避免同一输入多种等价拼法导致摘要或大小歧义。
        if base64.b64encode(payload).decode("ascii") != content_base64:
            raise ValueError
        packaged = make_script_package(payload, filename) if suffix == "py" else payload
        validate_package(packaged)
        with zipfile.ZipFile(io.BytesIO(packaged)) as archive:
            if any(_sensitive_name(member.filename) for member in archive.infolist()):
                raise ValueError
        return payload, "application/octet-stream" if suffix == "py" else "application/zip"
    except (ValueError, UnicodeError, binascii.Error, PackageError, zipfile.BadZipFile):
        raise ToolError(
            "INVALID_PACKAGE: 需要有效 UTF-8 .py 或 AutoJobs .zip 的标准 Base64；"
            "原文件不超过 20 MiB，禁止私钥、环境凭据及版本库元数据。"
        ) from None


def _sensitive_name(path: str) -> bool:
    for segment in path.replace("\\", "/").split("/"):
        lower = segment.lower()
        if lower in {".git", ".svn", ".hg", ".codex", ".autojobs-install", ".autojobs-upgrade"}:
            return True
        if lower.startswith(".env") or re.search(r"\.(pem|key|pfx|p12|sqlite|db)$", lower):
            return True
    return False
