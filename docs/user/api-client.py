#!/usr/bin/env python3
"""Python 3.12 标准库示例，无需安装依赖。

设置 AUTOJOBS_API_ROOT（HTTPS，完整 /api/open/v1/ 根地址）和
AUTOJOBS_API_TOKEN，再运行 python api-client.py --help。
调用方必须先把 request_id 与业务单据持久保存；超时后保留同一编号、
任务和参数重试，或用 result 续查。程序不会自动再次 POST。
退出码：0=确认业务成功，1=终态失败，2=未结束/请求结果未知/输入错误。
参数文件只做基础结构检查，完整业务约束仍由服务端和脚本检查。
"""

from __future__ import annotations

import argparse
import json
import math
import os
import re
import ssl
import sys
import time
from http.client import HTTPException
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler, Request, build_opener
from uuid import UUID

REQUEST_TIMEOUT = 15.0
# ScriptOutcome 本身最多 1 MiB，HTTP 外层运行元数据另占空间。
MAX_RESPONSE_BYTES = 2 * 1024 * 1024
TERMINAL = {"succeeded", "failed", "queue_expired", "cancelled", "stopped", "timed_out", "missed"}
KINDS = {"string", "number", "boolean", "input_file", "input_directory", "output_file", "output_directory"}


class ClientError(Exception):
    """只使用固定提示，避免网络异常或服务器正文泄漏凭据。"""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req: Request, fp: Any, code: int, msg: str,
                         headers: Any, newurl: str) -> None:
        raise ClientError("服务器返回跳转；已拒绝向其他地址发送凭据。")


def identifier(value: str) -> str:
    try:
        return str(UUID(value))
    except (ValueError, AttributeError, TypeError):
        raise argparse.ArgumentTypeError("编号必须是 UUID。") from None


def configuration() -> tuple[str, str]:
    root = os.environ.get("AUTOJOBS_API_ROOT", "")
    token = os.environ.get("AUTOJOBS_API_TOKEN", "")
    try:
        parsed = urlsplit(root)
        valid = (
            root.isascii() and not any(ord(c) <= 32 or ord(c) == 127 for c in root)
            and parsed.scheme == "https" and parsed.hostname
            and not parsed.username and not parsed.password
            and "@" not in parsed.netloc and "\\" not in root
            and "?" not in root and "#" not in root
            and parsed.path.endswith("/api/open/v1/")
            and not any(segment in {".", ".."} for segment in parsed.path.split("/"))
            and "%" not in parsed.path and "//" not in parsed.path
            and parsed.port != 0
            and re.fullmatch(r"[A-Za-z0-9.\-:\[\]]+", parsed.netloc)
        )
    except ValueError:
        valid = False
    if not valid:
        raise ClientError("AUTOJOBS_API_ROOT 必须是无用户信息、查询串或片段的 HTTPS 完整 /api/open/v1/ 根地址。")
    if not token or not token.isascii() or any(ord(c) <= 32 or ord(c) >= 127 for c in token):
        raise ClientError("AUTOJOBS_API_TOKEN 缺失或格式无效。")
    return root, token


def parameters_file(filename: str) -> list[dict[str, Any]]:
    try:
        with Path(filename).open("rb") as source:
            raw = source.read(32769)
        values = json.loads(raw.decode("utf-8-sig"))
        if len(raw) > 32768 or not isinstance(values, list) or len(values) > 64:
            raise ValueError
        names: set[str] = set()
        for entry in values:
            if not isinstance(entry, dict) or set(entry) != {"name", "kind", "value"}:
                raise ValueError
            name, kind, value = entry["name"], entry["kind"], entry["value"]
            if (not isinstance(name, str) or not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,63}", name)
                    or name in names or not isinstance(kind, str) or kind not in KINDS):
                raise ValueError
            names.add(name)
            if kind == "boolean":
                valid = type(value) is bool
            elif kind == "number":
                valid = type(value) in (int, float) and math.isfinite(value)
            else:
                valid = isinstance(value, str) and len(value) <= 2048
            if not valid:
                raise ValueError
        return values
    except (OSError, UnicodeError, ValueError, TypeError, OverflowError, RecursionError):
        raise ClientError("参数文件必须是至多 32 KiB 的合法 TaskParameter JSON 数组；请检查名称、类型和值。") from None


def redacted(value: Any, token: str) -> Any:
    if isinstance(value, dict):
        return {key.replace(token, "[已隐藏]"): "[已隐藏]" if re.search(
            r"password|token|cookie|secret|authorization|webhook|credential|api.?key", key, re.I
        ) else redacted(entry, token) for key, entry in value.items()}
    if isinstance(value, list):
        return [redacted(entry, token) for entry in value]
    if isinstance(value, str):
        value = value.replace(token, "[已隐藏]")
        value = re.sub(r"(?i)Bearer\s+\S+", "Bearer [已隐藏]", value)
        return re.sub(r"(?i)(password|token|secret|cookie|authorization|api.?key)\s*[=:]\s*[^\s,;&]+",
                      r"\1=[已隐藏]", value)
    return value


def request_json(opener: Any, root: str, token: str, path: str,
                 body: dict[str, Any] | None, timeout: float) -> tuple[int, dict[str, Any]]:
    payload = None if body is None else json.dumps(body, ensure_ascii=False, allow_nan=False).encode("utf-8")
    request = Request(root + path, data=payload, method="GET" if body is None else "POST",
                      headers={"Authorization": "Bearer " + token, "Accept": "application/json",
                               "Content-Type": "application/json"})
    try:
        with opener.open(request, timeout=timeout) as response:
            status = response.status
            raw = response.read(MAX_RESPONSE_BYTES + 1)
        if status not in {200, 202} or len(raw) > MAX_RESPONSE_BYTES:
            raise ClientError("服务器响应状态或大小不符合协议；请保留原请求编号。")
        result = json.loads(raw, parse_constant=lambda value: (_ for _ in ()).throw(ValueError()))
        if not isinstance(result, dict):
            raise ValueError
        return status, result
    except HTTPError as error:
        status = error.code
        error.close()
        raise ClientError(f"HTTP {status}；请检查授权、参数或稍后使用原请求编号重试。") from None
    except (URLError, OSError, TimeoutError, HTTPException):
        raise ClientError("网络或 TLS 请求失败，执行结果未知；请保留原请求编号，勿换号重跑。") from None
    except (ValueError, UnicodeError, RecursionError):
        raise ClientError("服务器未返回有效 JSON 对象，执行结果未知。") from None


def show(result: dict[str, Any], token: str, http_status: int) -> None:
    # 不采信服务端提供的 URL；请求始终由已校验的根地址和 UUID 构造。
    safe = {key: result[key] for key in (
        "run_id", "request_id", "state", "finished", "error_code", "message", "result"
    ) if key in result}
    print(json.dumps(redacted({"http_status": http_status, **safe}, token), ensure_ascii=True, allow_nan=False))


def outcome(status: int, result: dict[str, Any]) -> int:
    state = result.get("state")
    if not isinstance(state, str) or state not in TERMINAL or status != 200 or result.get("finished") is not True:
        return 2
    envelope = result.get("result")
    return 0 if state == "succeeded" and isinstance(envelope, dict) and envelope.get("status") == "success" else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    submit = commands.add_parser("submit", help="提交一次；先持久保存 request-id")
    submit.add_argument("--task-id", required=True, type=identifier)
    submit.add_argument("--request-id", required=True, type=identifier)
    submit.add_argument("--parameters-file")
    result_command = commands.add_parser("result", help="只查询已有运行，不会再次提交")
    result_command.add_argument("--run-id", required=True, type=identifier)
    for command in (submit, result_command):
        command.add_argument("--wait-seconds", type=int, default=0, help="等待上限 0–300 秒，默认只请求一次")
    args = parser.parse_args(argv)
    try:
        if not 0 <= args.wait_seconds <= 300:
            raise ClientError("wait-seconds 需要在 0–300 之间。")
        root, token = configuration()
        body = None
        if args.command == "submit":
            body = {"request_id": args.request_id}
            if args.parameters_file is not None:
                body["parameters"] = parameters_file(args.parameters_file)
        opener = build_opener(NoRedirect(), HTTPSHandler(context=ssl.create_default_context()))
        deadline = time.monotonic() + args.wait_seconds
        path = f"tasks/{args.task_id}/runs" if body is not None else f"runs/{args.run_id}/result"
        status, result = request_json(opener, root, token, path, body,
                                      min(REQUEST_TIMEOUT, args.wait_seconds) if args.wait_seconds else REQUEST_TIMEOUT)
        show(result, token, status)
        # POST 的 202 仅表示受理；即使响应包含成功字样也不能当作业务成功。
        if body is None:
            code = outcome(status, result)
            if code != 2:
                return code
        if args.wait_seconds == 0:
            return 2
        try:
            run_id = identifier(result.get("run_id")) if body is not None else args.run_id
        except argparse.ArgumentTypeError:
            raise ClientError("响应缺少有效运行编号；请保留原请求编号。") from None
        while time.monotonic() < deadline:
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            status, result = request_json(opener, root, token, f"runs/{run_id}/result", None,
                                          min(REQUEST_TIMEOUT, remaining))
            show(result, token, status)
            code = outcome(status, result)
            if code != 2:
                return code
            time.sleep(min(5.0, max(0.0, deadline - time.monotonic())))
        return 2
    except ClientError as error:
        print(str(error), file=sys.stderr)
        return 2
    except (RecursionError, ValueError, UnicodeError):
        print("响应无法安全处理，执行结果未知。", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
