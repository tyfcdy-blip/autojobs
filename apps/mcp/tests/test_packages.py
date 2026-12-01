import base64
import io
import json
import zipfile

import pytest
from autojobs_protocol.artifacts import MAX_PACKAGE_BYTES
from mcp.server.mcpserver.exceptions import ToolError

from autojobs_mcp.packages import MAX_BASE64_CHARACTERS, decode_package


def archive(entries: dict[str, bytes]) -> bytes:
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w") as package:
        for filename, contents in entries.items():
            package.writestr(filename, contents)
    return stream.getvalue()


def test_script_is_validated_without_execution() -> None:
    source = b"raise RuntimeError('must not execute during upload')\n"
    payload, mime = decode_package("main.py", base64.b64encode(source).decode())
    assert payload == source
    assert mime == "application/octet-stream"


def test_valid_zip_keeps_original_bytes() -> None:
    payload = archive({
        "autojobs.json": json.dumps({"entrypoint": "main.py"}).encode(),
        "main.py": b"print('test')",
    })
    actual, mime = decode_package("task.zip", base64.b64encode(payload).decode())
    assert actual == payload
    assert mime == "application/zip"


@pytest.mark.parametrize("filename", [
    "../main.py", "C:/main.py", "C:\\main.py", "/tmp/main.py", "main.py.exe", "task.txt",
    ".env.py", "dir/main.py", "main.py\x00", "CON.py", "a" * 198 + ".py",
])
def test_unsafe_filename_is_rejected_without_echo(filename: str) -> None:
    with pytest.raises(ToolError, match="INVALID_PACKAGE") as caught:
        decode_package(filename, base64.b64encode(b"print(1)").decode())
    assert filename not in str(caught.value)


@pytest.mark.parametrize("encoded", ["", "a", "%%%%", "eA==\n", "eB==", "秘密", "eA===="])
def test_invalid_or_noncanonical_base64(encoded: str) -> None:
    with pytest.raises(ToolError, match="INVALID_PACKAGE"):
        decode_package("main.py", encoded)


def test_size_checked_before_base64_decode() -> None:
    with pytest.raises(ToolError, match="INVALID_PACKAGE"):
        decode_package("main.py", "A" * (MAX_BASE64_CHARACTERS + 1))


def test_decoded_size_checked_before_package_validation() -> None:
    encoded = base64.b64encode(b"x" * (MAX_PACKAGE_BYTES + 1)).decode()
    with pytest.raises(ToolError, match="INVALID_PACKAGE"):
        decode_package("main.py", encoded)


@pytest.mark.parametrize("extra", [
    "../escape.py", "code/.env", "id.key", "client.pfx", "cache.sqlite", ".git/config",
    "nested/.autojobs-install/state.json",
])
def test_zip_security_validation(extra: str) -> None:
    payload = archive({"autojobs.json": b'{"entrypoint":"main.py"}', "main.py": b"pass", extra: b"secret"})
    with pytest.raises(ToolError, match="INVALID_PACKAGE") as caught:
        decode_package("task.zip", base64.b64encode(payload).decode())
    assert "secret" not in str(caught.value)


@pytest.mark.parametrize("payload", [
    b"not zip", archive({"main.py": b"pass"}),
    archive({"autojobs.json": b'{"entrypoint":"missing.py"}', "main.py": b"pass"}),
])
def test_malformed_archive_rejected(payload: bytes) -> None:
    with pytest.raises(ToolError, match="INVALID_PACKAGE"):
        decode_package("task.zip", base64.b64encode(payload).decode())
