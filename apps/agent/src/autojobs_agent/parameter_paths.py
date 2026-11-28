"""以执行端当前 Windows 身份检查参数路径，不创建或覆盖业务文件。"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any

from autojobs_protocol.parameters import TaskParameter, validate_parameters

from autojobs_agent.contracts import ProtocolError, require_plain_path


def _readable_directory(path: Path) -> None:
    if not path.is_dir():
        raise FileNotFoundError
    with os.scandir(path) as entries:
        next(entries, None)


def _writable_directory(path: Path) -> None:
    if not path.is_dir():
        raise FileNotFoundError
    # 随机排他临时文件验证当前身份可写；始终关闭和移除，不触碰业务文件。
    descriptor, temporary = tempfile.mkstemp(prefix=".autojobs-write-check-", dir=path)
    try:
        os.close(descriptor)
    finally:
        Path(temporary).unlink()


def inspect_parameter_paths(parameters: list[TaskParameter]) -> list[dict[str, Any]]:
    checks: list[dict[str, Any]] = []
    for parameter in parameters:
        if parameter.kind in ("string", "number", "boolean"):
            continue
        ready = False
        reason = ""
        try:
            path = require_plain_path(Path(str(parameter.value)))
            if parameter.kind == "input_file":
                if not path.is_file():
                    raise FileNotFoundError
                with path.open("rb") as source:
                    source.read(1)
            elif parameter.kind == "input_directory":
                _readable_directory(path)
            elif parameter.kind == "output_directory":
                _writable_directory(path)
            else:
                _writable_directory(path.parent)
                if path.exists():
                    if not path.is_file():
                        raise IsADirectoryError
                    # 不使用 w/a，不截断或创建目标；只获取已有文件的写句柄验证权限。
                    descriptor = os.open(path, os.O_WRONLY | os.O_BINARY)
                    os.close(descriptor)
            ready = True
            reason = "路径检查通过。"
        except FileNotFoundError:
            reason = "输入路径或输出目录不存在，请先在执行电脑准备好。"
        except PermissionError:
            reason = "当前执行端 Windows 用户没有所需访问权限，或文件被占用。"
        except ProtocolError:
            reason = "路径包含链接或重解析点，不支持作为受检文件路径。"
        except OSError:
            reason = "路径类型不符或访问失败，请检查执行电脑的磁盘、共享和文件占用。"
        checks.append({"component": f"parameter:{parameter.name}", "ready": ready,
                       "message": f"参数 {parameter.name}：{reason}"})
    return checks


def main() -> None:
    content = Path(os.environ["AUTOJOBS_PATH_CHECK_CONFIG"]).read_bytes()
    parameters = validate_parameters([TaskParameter.model_validate(value) for value in json.loads(content)])
    print(json.dumps(inspect_parameter_paths(parameters), ensure_ascii=False, allow_nan=False))


if __name__ == "__main__":
    main()
