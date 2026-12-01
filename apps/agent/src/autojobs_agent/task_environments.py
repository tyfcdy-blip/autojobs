"""在同一执行端内按任务和基础解释器复用受管环境，不搬移 Windows venv。"""

from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import Any

from autojobs_agent.contracts import ProtocolError, read_json_file, require_plain_path
from autojobs_agent.journal import Journal, JournalError


def environment_key(task_id: str, base_python: str) -> str:
    return hashlib.sha256((task_id + "\n" + os.path.normcase(base_python)).encode()).hexdigest()


def _owned_directory(state: Path, directory: Path) -> Path:
    parent = require_plain_path(state / "environments")
    target = require_plain_path(directory)
    if target.parent != parent:
        raise ProtocolError("ENVIRONMENT_OWNERSHIP", "任务环境不属于本执行端受管目录。")
    require_plain_path(target / "Scripts" / "python.exe")
    require_plain_path(target / "pyvenv.cfg")
    return target


def _legacy_directory(
    state: Path, previous: dict[str, Any], task_id: str, base_python: str,
) -> Path:
    request = previous.get("request") or {}
    report = previous.get("result") or {}
    manifest = request.get("manifest") if isinstance(request, dict) else None
    if (previous.get("task_id") != task_id or previous.get("state") != "succeeded"
            or not isinstance(manifest, dict) or manifest.get("task_id") != task_id
            or request.get("operation") != "prepare" or not isinstance(report, dict)
            or report.get("ready") is not True or not isinstance(manifest.get("python"), str)
            or os.path.normcase(manifest["python"])
            != os.path.normcase(base_python)):
        raise ProtocolError("ENVIRONMENT_OWNERSHIP", "旧任务环境缺少匹配的成功准备证据。")
    legacy = state / "environments" / hashlib.sha256(previous["run_id"].encode()).hexdigest()
    python = report.get("python")
    if not isinstance(python, str) or require_plain_path(Path(python)) != (
        require_plain_path(legacy / "Scripts" / "python.exe")
    ):
        raise ProtocolError("ENVIRONMENT_OWNERSHIP", "旧任务环境路径与准备证据不匹配。")
    target = _owned_directory(state, legacy)
    if not (target / "Scripts" / "python.exe").is_file() or not (target / "pyvenv.cfg").is_file():
        raise ProtocolError("ENVIRONMENT_MISSING", "旧任务环境缺失，请核实目录后恢复。")
    return target


def task_environment(
    state: Path, journal: Journal, task_id: str, base_python: str, *, prepare: bool = False,
) -> Path | None:
    """准备时建立归属记录；普通检查只读取，不安装或隐式认领。"""
    from autojobs_agent.runtime import atomic_json

    if not prepare and Path(base_python).parent.parent.parent == state / "environments":
        # 中台已选定受管解释器时直接复检，避免每次运行扫描历史准备记录。
        return None
    key = environment_key(task_id, base_python)
    fresh = state / "environments" / f"task-{key}"
    registry = require_plain_path(state / "task-environments" / f"{key}.json")
    expected = {"task_id": task_id, "base_python": os.path.normcase(base_python)}
    if registry.exists():
        record = read_json_file(registry, limit=8192)
        if (not isinstance(record, dict) or any(record.get(k) != v for k, v in expected.items())
                or not isinstance(record.get("directory"), str)):
            raise ProtocolError("ENVIRONMENT_OWNERSHIP", "任务环境登记不完整，请核实后恢复。")
        registered = _owned_directory(state, Path(record["directory"]))
        if registered != fresh:
            origin = record.get("origin_run_id")
            try:
                previous = journal.get(origin) if isinstance(origin, str) else None
            except JournalError:
                previous = None
            if previous is None or _legacy_directory(state, previous, task_id, base_python) != registered:
                raise ProtocolError("ENVIRONMENT_OWNERSHIP", "任务环境登记缺少原始准备证据。")
        return registered
    previous = journal.latest_prepared_environment(task_id, base_python)
    target: Path | None = None
    if previous:
        target = _legacy_directory(state, previous, task_id, base_python)
    elif prepare:
        target = _owned_directory(state, fresh)
        if target.exists():
            raise ProtocolError("ENVIRONMENT_OWNERSHIP", "环境目录已有内容但缺少归属记录，拒绝修改。")
    if prepare and target:
        registry.parent.mkdir(parents=True, exist_ok=True)
        atomic_json(registry, {**expected, "directory": str(target),
                              "origin_run_id": previous["run_id"] if previous else None})
    return target
