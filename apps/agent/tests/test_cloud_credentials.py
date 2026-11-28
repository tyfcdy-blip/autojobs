from __future__ import annotations

import os
import subprocess
from pathlib import Path

import pytest
from autojobs_protocol.models import RegisterResponse

from autojobs_agent.cloud.credentials import CredentialStore, Registration
from autojobs_agent.cloud.errors import CloudError
from autojobs_agent.contracts import ProtocolError


def registration() -> Registration:
    return Registration(server_url="http://127.0.0.1:8765", identity=RegisterResponse(
        device_id="00000000-0000-0000-0000-000000000001", device_name="隔离测试电脑",
        device_token="T" * 43, heartbeat_interval_seconds=15, offline_after_seconds=60,
    ))


@pytest.mark.windows
def test_dpapi_roundtrip_and_atomic_sequence(tmp_path: Path) -> None:
    store = CredentialStore(tmp_path)
    original = registration()
    store.save(original, create=True)
    ciphertext = store.path.read_bytes()
    assert original.identity.device_token.encode() not in ciphertext
    assert original.server_url.encode() not in ciphertext
    assert store.load() == original
    updated = original.model_copy(update={"sequence": 4})
    store.save(updated)
    assert store.load() == updated
    assert not list(tmp_path.glob(".registration-*"))
    with pytest.raises(CloudError, match="不能覆盖"):
        store.save(original, create=True)
    assert store.load() == updated


@pytest.mark.windows
@pytest.mark.parametrize("payload", [b"corrupt-secret-material", b"x" * 65_537])
def test_corrupt_credentials_are_not_exposed_or_deleted(tmp_path: Path, payload: bytes) -> None:
    store = CredentialStore(tmp_path)
    store.path.write_bytes(payload)
    with pytest.raises(CloudError) as caught:
        store.load()
    assert caught.value.code == "CREDENTIAL_READ_FAILED"
    assert "corrupt-secret" not in str(caught.value)
    assert store.path.read_bytes() == payload


@pytest.mark.windows
def test_disk_write_failure_preserves_previous_identity(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    store = CredentialStore(tmp_path)
    original = registration()
    store.save(original, create=True)

    def denied(*args: object) -> None:
        raise PermissionError("secret path not for logging")

    monkeypatch.setattr(os, "replace", denied)
    with pytest.raises(CloudError) as caught:
        store.save(original.model_copy(update={"sequence": 3}))
    assert caught.value.code == "CREDENTIAL_WRITE_FAILED"
    assert "secret path" not in str(caught.value)
    assert store.load() == original
    assert not list(tmp_path.glob(".registration-*"))


@pytest.mark.windows
def test_registration_junction_rejected(tmp_path: Path) -> None:
    target, junction = tmp_path / "target", tmp_path / "junction"
    target.mkdir()
    subprocess.run(["cmd", "/d", "/c", "mklink", "/J", str(junction), str(target)],
                   check=True, capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW)
    try:
        with pytest.raises(ProtocolError):
            CredentialStore(junction)
        assert not list(target.iterdir())
    finally:
        junction.rmdir()
