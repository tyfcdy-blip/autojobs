from __future__ import annotations

import getpass
import json
import warnings
from pathlib import Path

import httpx
import pytest
from test_cloud_credentials import registration

from autojobs_agent.cli import _pairing_code, _parser
from autojobs_agent.cloud.client import DeviceClient
from autojobs_agent.cloud.credentials import CredentialStore
from autojobs_agent.cloud.errors import CloudError
from autojobs_agent.cloud.pairing import pair_device

pytestmark = pytest.mark.windows


def test_pair_only_protects_identity_and_never_creates_journal(tmp_path: Path) -> None:
    requests = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        assert json.loads(request.content)["pairing_code"] == "C" * 43
        return httpx.Response(201, json=registration().identity.model_dump())

    result = pair_device(tmp_path, "http://127.0.0.1:8765", lambda: "C" * 43,
                         client_factory=lambda origin: DeviceClient(origin, transport=httpx.MockTransport(handler)))
    assert result["status"] == "paired"
    assert CredentialStore(tmp_path).load().identity == registration().identity
    assert len(requests) == 1
    assert not (tmp_path / "journal.sqlite3").exists()
    assert "T" * 43 not in json.dumps(result)
    assert "C" * 43 not in json.dumps(result)


def test_existing_pairing_refuses_before_prompt_or_network(tmp_path: Path) -> None:
    CredentialStore(tmp_path).save(registration(), create=True)

    def forbidden() -> str:
        raise AssertionError("不应读取配对码")

    with pytest.raises(CloudError) as caught:
        pair_device(tmp_path, "http://127.0.0.1", forbidden)
    assert caught.value.code == "ALREADY_PAIRED"
    assert CredentialStore(tmp_path).load() == registration()


def test_invalid_code_does_not_expose_input_or_send(tmp_path: Path) -> None:
    with pytest.raises(CloudError) as caught:
        pair_device(tmp_path, "http://127.0.0.1", lambda: "private-invalid-code")
    assert caught.value.code == "INVALID_PAIRING_CODE"
    assert "private-invalid" not in str(caught.value)
    assert not list(tmp_path.iterdir())


def test_cli_never_accepts_pairing_code_in_argv_or_echo_fallback(monkeypatch: pytest.MonkeyPatch) -> None:
    options = _parser().parse_args(["--state-dir", "example", "pair", "--server-url", "https://example.com"])
    assert not hasattr(options, "pairing_code")

    def fallback(prompt: str) -> str:
        warnings.warn("not a terminal", getpass.GetPassWarning, stacklevel=1)
        raise AssertionError("不得继续读取明文")

    monkeypatch.setattr(getpass, "getpass", fallback)
    with pytest.raises(CloudError) as caught:
        _pairing_code()
    assert caught.value.code == "INTERACTIVE_INPUT_REQUIRED"
