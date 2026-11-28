"""只隔离终止外部进程边界，验证测试夹具不会漏掉后端清理。"""

import subprocess
from unittest.mock import Mock

import pytest
from m1a_fixture import LiveFixture


def test_worker_cleanup_failure_still_attempts_server() -> None:
    fixture = object.__new__(LiveFixture)
    fixture.worker, fixture.server = Mock(), Mock()
    cleanup = Mock(side_effect=[PermissionError("isolated failure"), None])
    fixture.stop_process = cleanup
    with pytest.raises(PermissionError):
        fixture.close()
    assert cleanup.call_args_list[0].args == (fixture.worker,)
    assert cleanup.call_args_list[1].args == (fixture.server,)


@pytest.mark.parametrize("exited", [False, True])
def test_taskkill_failure_only_tolerates_process_already_exited(
    monkeypatch: pytest.MonkeyPatch, exited: bool,
) -> None:
    process = Mock(pid=12345)
    process.poll.side_effect = [None, 0 if exited else None]
    failure = subprocess.CalledProcessError(128, "taskkill")
    terminate = Mock(side_effect=failure)
    monkeypatch.setattr(subprocess, "run", terminate)
    if exited:
        LiveFixture.stop_process(process)
        process.wait.assert_called_once_with(timeout=15)
    else:
        with pytest.raises(subprocess.CalledProcessError):
            LiveFixture.stop_process(process)
        process.wait.assert_not_called()
    assert terminate.call_args.args[0] == ["taskkill", "/PID", "12345", "/T", "/F"]
