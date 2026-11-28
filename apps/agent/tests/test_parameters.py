from __future__ import annotations

import json
import os
import stat
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from autojobs_protocol.parameters import TaskParameter

from autojobs_agent.contracts import RunRequest, TaskManifest
from autojobs_agent.environment import _probe_parameter_paths
from autojobs_agent.journal import Journal
from autojobs_agent.parameter_paths import inspect_parameter_paths
from autojobs_agent.runtime import Worker, run_directory
from autojobs_agent.script_sdk import get_parameters
from autojobs_agent.windows.process import ProcessCleanupError


def test_sdk_no_parameters_keeps_legacy_behavior(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("AUTOJOBS_PARAMETERS_PATH", raising=False)
    assert get_parameters() == {}


def test_sdk_reads_chinese_scalar_parameters(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    parameters = {"input": "D:\\资料 空格\\报表.xlsx", "count": 7, "ratio": 2.5, "enabled": False}
    source = tmp_path / "参数.json"
    source.write_text(json.dumps(parameters, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setenv("AUTOJOBS_PARAMETERS_PATH", str(source))
    assert get_parameters() == parameters


@pytest.mark.parametrize("content", [
    b'[]', b'{"a":1,"a":2}', b'{"a":NaN}', b'{"a":1e999}', b'{"a":null}',
    b'{"a":9007199254740992}',
    b'{"a":[]}', b'{"a":"\\ud800"}', b'{"a-b":2}', b'{"a\\n":2}', b'\xff',
    b'"' + b'x' * 33000 + b'"', b'{"a":"' + b'x' * 2049 + b'"}',
])
def test_sdk_rejects_malformed_parameter_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, content: bytes,
) -> None:
    source = tmp_path / "parameters.json"
    source.write_bytes(content)
    monkeypatch.setenv("AUTOJOBS_PARAMETERS_PATH", str(source))
    with pytest.raises(ValueError):
        get_parameters()


def test_sdk_missing_explicit_file_fails(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("AUTOJOBS_PARAMETERS_PATH", str(tmp_path / "missing.json"))
    with pytest.raises(FileNotFoundError):
        get_parameters()


def test_path_checks_preserve_existing_files_and_leave_no_probe(tmp_path: Path) -> None:
    existing = tmp_path / "已有数据.txt"
    existing.write_text("不覆盖", encoding="utf-8")
    paths = [TaskParameter(name="input", kind="input_file", value=str(existing)),
             TaskParameter(name="folder", kind="input_directory", value=str(tmp_path)),
             TaskParameter(name="output", kind="output_directory", value=str(tmp_path)),
             TaskParameter(name="target", kind="output_file", value=str(existing))]
    assert all(check["ready"] for check in inspect_parameter_paths(paths))
    assert existing.read_text(encoding="utf-8") == "不覆盖"
    assert list(tmp_path.iterdir()) == [existing]


def test_readonly_output_fails_without_changing_file(tmp_path: Path) -> None:
    target = tmp_path / "readonly.txt"
    target.write_text("original", encoding="utf-8")
    os.chmod(target, stat.S_IREAD)
    try:
        result = inspect_parameter_paths([TaskParameter(name="output", kind="output_file", value=str(target))])
        assert result[0]["ready"] is False
        assert "权限" in result[0]["message"]
        assert target.read_text(encoding="utf-8") == "original"
    finally:
        os.chmod(target, stat.S_IWRITE)


def enqueue_parameters(tmp_path: Path, parameters: list[TaskParameter], body: str) -> tuple[Path, Journal]:
    task_root = tmp_path / "脚本 包"
    task_root.mkdir()
    (task_root / "main.py").write_text(body, encoding="utf-8")
    request = RunRequest(run_id="parameters-1", task_root=str(task_root), parameters=parameters,
                         manifest=TaskManifest(task_id="parameter-task", python=sys.executable,
                             entrypoint="main.py", queue_timeout_seconds=60))
    state = tmp_path / "state"
    journal = Journal(state / "journal.sqlite3")
    journal.enqueue(run_id=request.run_id, task_id=request.manifest.task_id,
                    request=request.model_dump(), queue_timeout_seconds=60)
    return state, journal


@pytest.mark.windows
@pytest.mark.integration
def test_real_script_uses_external_input_and_output_and_preserves_cwd(tmp_path: Path) -> None:
    input_path = tmp_path / "外部 输入.txt"
    input_path.write_text("数据42", encoding="utf-8")
    output_path = tmp_path / "指定 输出.txt"
    parameters = [TaskParameter(name="input", kind="input_file", value=str(input_path)),
                  TaskParameter(name="output", kind="output_file", value=str(output_path)),
                  TaskParameter(name="suffix", kind="string", value="完成"),
                  TaskParameter(name="count", kind="number", value=3),
                  TaskParameter(name="flag", kind="boolean", value=False)]
    body = '''from pathlib import Path
from autojobs_agent.script_sdk import get_parameters, write_result
p = get_parameters()
Path(p['output']).write_text(Path(p['input']).read_text(encoding='utf-8') + p['suffix'], encoding='utf-8')
write_result('success', '完成', {'cwd': str(Path.cwd()), 'count': p['count'], 'flag': p['flag']})
'''
    state, journal = enqueue_parameters(tmp_path, parameters, body)
    Worker(state).serve(once=True)
    record = journal.get("parameters-1")
    assert record["state"] == "succeeded", record
    assert output_path.read_text(encoding="utf-8") == "数据42完成"
    assert record["result"]["result"] == {"cwd": str(tmp_path / "脚本 包"), "count": 3, "flag": False}
    assert json.loads((run_directory(state, "parameters-1") / "parameters.json").read_text(encoding="utf-8")) == {
        parameter.name: parameter.value for parameter in parameters}


@pytest.mark.windows
@pytest.mark.integration
@pytest.mark.parametrize("kind", ["input_file", "input_directory", "output_file", "output_directory"])
def test_missing_path_reports_reason_and_does_not_start_business(tmp_path: Path, kind: str) -> None:
    path = tmp_path / "missing" / "target"
    parameter = TaskParameter.model_validate({"name": "missing_path", "kind": kind, "value": str(path)})
    state, journal = enqueue_parameters(tmp_path, [parameter], "raise AssertionError('不应运行')")
    Worker(state).serve(once=True)
    record = journal.get("parameters-1")
    assert record["state"] == "failed"
    assert record["pid"] is None
    assert record["error_code"] == "ENVIRONMENT_NOT_READY"
    assert any(check["component"] == "parameter:missing_path" and not check["ready"]
               and "不存在" in check["message"] for check in record["result"]["checks"])
    assert not (tmp_path / "missing").exists()


@pytest.mark.parametrize("cleanup_fails", [False, True])
def test_path_probe_timeout_cleans_owned_process_or_reports_cleanup_failure(
    monkeypatch: pytest.MonkeyPatch, cleanup_fails: bool,
) -> None:
    from autojobs_agent import environment

    closed: list[bool] = []

    def close() -> None:
        closed.append(True)
        if cleanup_fails:
            raise RuntimeError("故障注入：资源清理未确认")

    process = SimpleNamespace(poll=lambda: None, active_process_count=lambda: 1, close=close)
    monkeypatch.setattr(environment.WindowsJobProcess, "spawn", lambda **kwargs: process)
    clock = iter([0.0, 11.0])
    monkeypatch.setattr(environment, "time", SimpleNamespace(monotonic=lambda: next(clock), sleep=lambda _: None))
    parameters = [TaskParameter(name="shared", kind="input_directory", value=r"\\server\share")]
    if cleanup_fails:
        with pytest.raises(ProcessCleanupError):
            _probe_parameter_paths(parameters, None)
    else:
        checks = _probe_parameter_paths(parameters, None)
        assert checks == [{"component": "parameter:shared", "ready": False,
                           "message": "路径检查超时，请检查网络共享是否可达。"}]
    assert closed == [True]
