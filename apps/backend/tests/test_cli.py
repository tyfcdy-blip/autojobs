import getpass
import warnings

import pytest
from pydantic import SecretStr

from autojobs import cli
from autojobs.settings import Settings


def test_cli_refuses_password_echo_fallback(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("sys.argv", ["autojobs-server", "admin-create", "--username", "admin_one"])
    monkeypatch.setattr(
        cli,
        "Settings",
        lambda: Settings(database_url=SecretStr("postgresql+psycopg://example.invalid/test")),
    )

    def unavailable_terminal(prompt: str) -> str:
        warnings.warn("terminal cannot hide password", getpass.GetPassWarning, stacklevel=1)
        raise AssertionError("警告必须在读取密码之前终止")

    monkeypatch.setattr(getpass, "getpass", unavailable_terminal)
    with pytest.raises(SystemExit) as exit_code:
        cli.main()
    assert exit_code.value.code == 1
    assert "需要支持密码隐藏输入" in capsys.readouterr().err
