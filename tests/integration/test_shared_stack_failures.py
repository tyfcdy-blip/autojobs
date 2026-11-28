"""只模拟Docker进程边界，验证故障时仍清理其他资源并保存失败证据。"""

import json
import subprocess
from pathlib import Path

import pytest
import verify_shared_stack as verifier


@pytest.mark.parametrize(
    "failure", [OSError("unavailable"), subprocess.TimeoutExpired("docker", 1)]
)
def test_command_failures_have_safe_catchable_boundary(
    monkeypatch: pytest.MonkeyPatch, failure: Exception
) -> None:
    def fail(*args: object, **kwargs: object) -> None:
        raise failure

    monkeypatch.setattr(verifier.subprocess, "run", fail)
    with pytest.raises(RuntimeError, match="验证步骤不可用或超时"):
        verifier.command(["docker", "inspect", "validation-only"])


def test_cleanup_timeout_continues_and_records_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "data/tmp").mkdir(parents=True)
    evidence = tmp_path / "evidence"
    evidence.mkdir()
    removed: list[str] = []
    created = 0

    def emulate(arguments: list[str], **kwargs: object) -> subprocess.CompletedProcess[str]:
        nonlocal created
        if arguments[1:3] == ["network", "create"]:
            created += 1
            identifier = "proxy-fixture" if created == 1 else "database-fixture"
            return subprocess.CompletedProcess(arguments, 0, identifier, "")
        if arguments[1] == "run":
            raise OSError("fixture database launch unavailable")
        if arguments[1:3] == ["network", "rm"]:
            removed.append(arguments[-1])
            if arguments[-1] == "database-fixture":
                raise subprocess.TimeoutExpired(arguments, 1)
            return subprocess.CompletedProcess(arguments, 0, "", "")
        raise AssertionError("unexpected external operation")

    monkeypatch.setattr(verifier, "ROOT", tmp_path)
    monkeypatch.setattr(verifier.subprocess, "run", emulate)
    with pytest.raises(RuntimeError, match="资源清理失败"):
        verifier.validate_stack(tmp_path, evidence, "validation:only", tmp_path / "python.exe")
    assert removed == ["database-fixture", "proxy-fixture"]
    report = json.loads((evidence / "results.json").read_text(encoding="utf-8"))
    assert report["passed"] is False
    assert report["cleanup"] is False
    assert report["cleanup_failures"] == ["network_cleanup"]
    assert report["project"].startswith("autojobs-shared-check-")
