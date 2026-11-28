"""接收配对窗口的匿名管道输入；协议和凭据保存复用执行端既有实现。"""

from __future__ import annotations

import argparse
import io
import json
import sys
from pathlib import Path
from typing import Any

from autojobs_agent.cloud.client import machine_info
from autojobs_agent.cloud.errors import CloudError
from autojobs_agent.cloud.pairing import pair_device
from autojobs_protocol.models import SecretToken
from pydantic import TypeAdapter, ValidationError


def pair_from_input(raw: str, state_dir: Path, server_url: str, ca_file: Path | None = None) -> dict[str, Any]:
    try:
        # 仅清除复制时可能带入的外围空白；内部字符仍严格按共享43位协议校验。
        code = TypeAdapter(SecretToken).validate_python(raw.strip())
    except ValidationError:
        return {"ok": False, "code": "INVALID_PAIRING_CODE",
                "message": "配对码应为43位英文字母、数字、短横线或下划线，请重新复制。"}
    try:
        machine_info()
    except (ValidationError, OSError, ValueError, RuntimeError):
        return {"ok": False, "code": "MACHINE_INFO_INVALID",
                "message": "配对码格式正确，但电脑信息无法校验。请检查电脑名称和执行端安装，保留此错误码。"}
    try:
        state = pair_device(state_dir, server_url, lambda: code, ca_file=ca_file)
    except CloudError as error:
        message = str(error)
        if error.code == "SERVER_REJECTED":
            message = "中台拒绝了配对，请重新生成尚未使用的配对码；如果新码仍失败，请保留错误码联系维护人员。"
        return {"ok": False, "code": error.code, "message": message}
    except (OSError, ValueError, RuntimeError):
        return {"ok": False, "code": "PAIRING_LOCAL_ERROR",
                "message": "本机配对处理失败。请保留原状态目录，检查权限、机器信息和执行端版本。"}
    return {"ok": True, "device_name": state["device_name"], "status": state["status"]}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state-dir", required=True, type=Path)
    parser.add_argument("--server-url", required=True)
    parser.add_argument("--ca-file", type=Path)
    options = parser.parse_args()
    if isinstance(sys.stdout, io.TextIOWrapper):
        sys.stdout.reconfigure(encoding="utf-8")
    if sys.stdin.isatty():
        result = {"ok": False, "code": "DIALOG_INPUT_REQUIRED", "message": "请通过启动执行端的配对窗口操作。"}
    else:
        raw = sys.stdin.buffer.read(1024)
        try:
            contents = raw.decode("utf-8-sig") if len(raw) < 1024 else ""
        except UnicodeDecodeError:
            contents = ""
        result = pair_from_input(contents, options.state_dir, options.server_url, options.ca_file)
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["ok"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
