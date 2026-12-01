"""本地文件经标准 MCP 上传；令牌来自环境变量，不经模型参数传递。"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
import ssl
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path
from typing import Any

from build_task import MAX_BYTES, read_file

MAX_RESPONSE = 2 * 1024 * 1024


class UploadError(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req: Any, fp: Any, code: int, msg: str,
                         headers: Any, newurl: str) -> None:
        return None


def validate_url(value: str) -> str:
    if any(ord(char) <= 32 or ord(char) == 127 for char in value) or "\\" in value:
        raise ValueError("MCP 地址包含非法字符。")
    parsed = urllib.parse.urlsplit(value)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username is not None
            or parsed.password is not None or parsed.query or parsed.fragment
            or not re.fullmatch(r"(?:/[A-Za-z0-9_-]+)+/", parsed.path)
            or parsed.port == 0):
        raise ValueError("MCP 地址必须是无凭据、查询参数的 HTTPS 完整端点，保留末尾斜杠。")
    return value


def parse_response(payload: bytes, content_type: str, expected_id: int) -> dict[str, Any]:
    try:
        if content_type.split(";", 1)[0].strip().lower() == "text/event-stream":
            messages = []
            lines: list[str] = []
            for line in payload.decode("utf-8").splitlines() + [""]:
                if not line:
                    if lines:
                        messages.append(json.loads("\n".join(lines)))
                    lines = []
                elif line.startswith("data:"):
                    lines.append(line[5:].lstrip(" "))
        else:
            messages = [json.loads(payload)]
        matches = [message for message in messages if isinstance(message, dict)
                   and message.get("jsonrpc") == "2.0" and message.get("id") == expected_id]
        if len(matches) != 1:
            raise ValueError
        message = matches[0]
        if "error" in message:
            raise UploadError("MCP_ERROR", "MCP 拒绝请求，请核对工具权限、任务和参数。")
        if not isinstance(message.get("result"), dict):
            raise TypeError
        return message["result"]
    except (ValueError, TypeError, UnicodeError, RecursionError) as error:
        raise UploadError("INVALID_RESPONSE", "MCP 响应格式无效，请先查询任务版本确认结果。") from error


def post(opener: Any, url: str, token: str, message: dict[str, Any], *,
         protocol: str | None = None, session: str | None = None,
         mutation: bool = False) -> tuple[dict[str, Any], str | None]:
    headers = {"Authorization": "Bearer " + token, "Content-Type": "application/json",
               "Accept": "application/json, text/event-stream"}
    if protocol:
        headers["MCP-Protocol-Version"] = protocol
    if session:
        headers["Mcp-Session-Id"] = session
    request = urllib.request.Request(url, data=json.dumps(message).encode("utf-8"),
                                     headers=headers, method="POST")
    try:
        with opener.open(request, timeout=30) as response:
            payload = response.read(MAX_RESPONSE + 1)
            if len(payload) > MAX_RESPONSE:
                raise UploadError("RESPONSE_TOO_LARGE", "响应过大，请先查询任务版本确认结果。")
            session_id = response.headers.get("Mcp-Session-Id")
            if session_id is not None and not re.fullmatch(r"[\x21-\x7e]{1,256}", session_id):
                raise UploadError("INVALID_SESSION", "MCP 会话响应无效。")
            if "id" not in message:
                if response.status not in (200, 202, 204):
                    raise UploadError("MCP_ERROR", "MCP 初始化确认失败。")
                return {}, session_id
            return parse_response(payload, response.headers.get("Content-Type", ""),
                                  message["id"]), session_id
    except urllib.error.HTTPError as error:
        error.close()
        if error.code in (401, 403):
            raise UploadError("AUTH_REQUIRED", "Token 无效、过期或无此操作权限。") from None
        code = "UNKNOWN_OUTCOME" if mutation else "HTTP_ERROR"
        raise UploadError(code, "MCP 请求未完成；写入结果需查询版本记录确认，不要盲目重试。") from None
    except (urllib.error.URLError, TimeoutError, OSError) as error:
        code = "UNKNOWN_OUTCOME" if mutation else "CONNECTION_FAILED"
        raise UploadError(code, "连接未完成；若已发送上传请求，请先查询版本记录。") from error


def upload(url: str, task_id: str, path: Path, token: str, *,
           ca_file: Path | None = None, opener: Any = None) -> dict[str, Any]:
    url = validate_url(url)
    task_id = str(uuid.UUID(task_id))
    if not token or len(token) > 4096 or any(ord(char) <= 32 or ord(char) > 126 for char in token):
        raise ValueError("Token 未设置或格式无效。")
    if path.suffix.lower() not in (".py", ".zip") or not 1 <= len(path.name) <= 200:
        raise ValueError("只允许上传 .py 或 .zip。")
    payload = read_file(path, MAX_BYTES)
    if not payload:
        raise ValueError("上传文件为空。")
    if opener is None:
        context = ssl.create_default_context(cafile=str(ca_file) if ca_file else None)
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect(),
                                             urllib.request.HTTPSHandler(context=context))
    initialized, session = post(opener, url, token, {
        "jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
            "protocolVersion": "2025-06-18", "capabilities": {},
            "clientInfo": {"name": "autojobs-skill-upload", "version": "2.0.0"}}})
    protocol = initialized.get("protocolVersion")
    if protocol not in ("2024-11-05", "2025-03-26", "2025-06-18"):
        raise UploadError("PROTOCOL_UNSUPPORTED", "服务器未协商兼容的 MCP 协议版本。")
    post(opener, url, token, {"jsonrpc": "2.0", "method": "notifications/initialized"},
         protocol=protocol, session=session)
    result, _ = post(opener, url, token, {
        "jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {
            "name": "autojobs_upload_version", "arguments": {
                "task_id": task_id, "filename": path.name,
                "content_base64": base64.b64encode(payload).decode("ascii")}}},
        protocol=protocol, session=session, mutation=True)
    if result.get("isError"):
        raise UploadError("TOOL_ERROR", "上传工具返回失败，请核对任务权限、包声明与大小。")
    # 只允许上传所需的公开结果字段，不把意外的服务端文本/秘密回显到模型。
    structured = result.get("structuredContent")
    if not isinstance(structured, dict):
        for content in result.get("content", []) if isinstance(result.get("content"), list) else []:
            if isinstance(content, dict) and content.get("type") == "text":
                try:
                    candidate = json.loads(content.get("text", ""))
                except (ValueError, TypeError):
                    continue
                if isinstance(candidate, dict):
                    structured = candidate
                    break
    if not isinstance(structured, dict):
        raise UploadError("INVALID_RESPONSE", "上传响应缺少结构化结果，请查询版本列表确认。")
    try:
        version = {"id": str(uuid.UUID(structured["id"])),
                   "task_id": str(uuid.UUID(structured["task_id"])),
                   "filename": structured["filename"], "sha256": structured["sha256"],
                   "size_bytes": structured["size_bytes"]}
        if (version["task_id"] != task_id or version["filename"] != path.name
                or not isinstance(version["sha256"], str)
                or re.fullmatch(r"[0-9a-f]{64}", version["sha256"]) is None
                or type(version["size_bytes"]) is not int
                or not 0 < version["size_bytes"] <= MAX_BYTES):
            raise ValueError
    except (ValueError, TypeError, KeyError, AttributeError):
        raise UploadError("INVALID_RESPONSE", "上传结果与本次任务不符，请查询版本列表确认。") from None
    local_digest = hashlib.sha256(payload).hexdigest()
    if path.suffix.lower() == ".zip" and version["sha256"] != local_digest:
        raise UploadError("DIGEST_MISMATCH", "服务器任务包摘要不符，请查询版本记录，不要启用定时。")
    return {"version": version, "local_sha256": local_digest}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", required=True)
    parser.add_argument("--task-id", required=True)
    parser.add_argument("--file", required=True, type=Path)
    parser.add_argument("--token-env", default="AUTOJOBS_MCP_TOKEN")
    parser.add_argument("--ca-file", type=Path)
    args = parser.parse_args()
    try:
        result = upload(args.url, args.task_id, args.file, os.environ.get(args.token_env, ""),
                        ca_file=args.ca_file)
        print(json.dumps(result, ensure_ascii=False))
    except UploadError as error:
        print(json.dumps({"error": error.code, "message": str(error)}, ensure_ascii=False))
        raise SystemExit(1) from None
    except (ValueError, OSError):
        print(json.dumps({"error": "INVALID_INPUT", "message": "请检查地址、Token环境变量、文件与任务UUID。"},
                         ensure_ascii=False))
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
