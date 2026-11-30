from __future__ import annotations

import json
import ssl
import subprocess
import threading
from collections.abc import Iterator
from contextlib import nullcontext
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import httpx
import pytest
import win32crypt
from autojobs_protocol.artifacts import make_script_package
from pydantic import ValidationError
from test_cloud_credentials import registration
from test_remote_execution import command_for

from autojobs_agent.cli import _parser
from autojobs_agent.cloud.client import DeviceClient
from autojobs_agent.cloud.credentials import CredentialStore, Registration
from autojobs_agent.cloud.errors import CloudError
from autojobs_agent.cloud.execution import RemoteExecution, authorize
from autojobs_agent.cloud.execution_client import ExecutionClient
from autojobs_agent.cloud.pairing import pair_device
from autojobs_agent.cloud.reporter import DeviceReporter
from autojobs_agent.cloud.tls import MAX_CA_PEM_BYTES, ca_context, read_ca_file, validate_ca_pem
from autojobs_agent.contracts import RunRequest, TaskManifest


@pytest.fixture(scope="module")
def tls_certificates() -> dict[str, str]:
    backend_python = Path(__file__).resolve().parents[2] / "backend/.venv/Scripts/python.exe"
    if not backend_python.is_file():
        pytest.skip("真实 TLS 用例需要仓库 backend 环境的 cryptography 生成一次性证书")
    result = subprocess.run([str(backend_python), str(Path(__file__).with_name("create_tls_certificates.py"))],
                            capture_output=True, check=True, timeout=30,
                            creationflags=subprocess.CREATE_NO_WINDOW)
    return json.loads(result.stdout)


@pytest.fixture
def tls_server(tmp_path: Path, tls_certificates: dict[str, str]) -> Iterator[str]:
    certificate_path, key_path = tmp_path / "server.pem", tmp_path / "server.key"
    certificate_path.write_text(tls_certificates["leaf"], encoding="ascii")
    key_path.write_text(tls_certificates["key"], encoding="ascii")
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(certificate_path, key_path)

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            assert self.headers.get("Authorization") == "Bearer " + "T" * 43
            if self.path.endswith("/self"):
                payload = registration().identity.model_dump(exclude={"device_token"}) | {"last_sequence": 0}
            else:
                payload = {"command": None}
            contents = json.dumps(payload).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(contents)))
            self.end_headers()
            self.wfile.write(contents)

        def log_message(self, format: str, *args: object) -> None:
            return

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        server.socket = context.wrap_socket(server.socket, server_side=True)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield f"https://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join(timeout=5)
            assert not thread.is_alive()


@pytest.mark.parametrize("contents", ["", "not-a-certificate", "x" * (MAX_CA_PEM_BYTES + 1),
    "-----BEGIN PRIVATE KEY-----\nprivate\n-----END PRIVATE KEY-----", "证书"])
def test_invalid_ca_rejected_without_echo(tmp_path: Path, contents: str) -> None:
    certificate_path = tmp_path / "root-ca.pem"
    certificate_path.write_text(contents, encoding="utf-8")
    with pytest.raises(CloudError) as error:
        read_ca_file(certificate_path)
    assert error.value.code == "INVALID_CA_FILE"
    assert "private" not in str(error.value)
    assert "not-a-certificate" not in str(error.value)
    with pytest.raises(CloudError) as error:
        DeviceClient("https://example.com", ca_pem=contents)
    assert error.value.code == "INVALID_CA_FILE"


def test_ca_boundaries_and_private_key_or_leaf_rejected(tls_certificates: dict[str, str], tmp_path: Path) -> None:
    root = tls_certificates["ca"]
    assert validate_ca_pem(None) is None
    context = ca_context(root)
    assert context.check_hostname
    assert context.verify_mode == ssl.CERT_REQUIRED
    assert len(context.get_ca_certs()) == 1
    assert validate_ca_pem(root + tls_certificates["other_ca"]) is not None
    padded = root + " " * (MAX_CA_PEM_BYTES - len(root))
    assert validate_ca_pem(padded) == padded
    for invalid in (padded + " ", tls_certificates["leaf"], root + tls_certificates["key"], root + "annotation"):
        with pytest.raises(ValueError):
            validate_ca_pem(invalid)
        with pytest.raises(ValidationError):
            Registration.model_validate(registration().model_dump() | {"ca_pem": invalid})
    with pytest.raises(CloudError, match="公共 CA"):
        read_ca_file(tmp_path / "missing.pem")


@pytest.mark.integration
@pytest.mark.parametrize("client_class", [DeviceClient, ExecutionClient])
@pytest.mark.parametrize("trust", ["correct", "absent", "other", "hostname"])
@pytest.mark.parametrize("prefix", ["", "/autojobs"])
def test_real_tls_preserves_chain_and_hostname_verification(
    tls_server: str, tls_certificates: dict[str, str], client_class: type[DeviceClient], trust: str, prefix: str,
) -> None:
    origin = tls_server.replace("127.0.0.1", "localhost") if trust == "hostname" else tls_server
    ca_pem = None if trust == "absent" else tls_certificates["other_ca" if trust == "other" else "ca"]
    client = client_class(origin + prefix, ca_pem=ca_pem)
    try:
        def request() -> Any:
            return client.command("T" * 43) if isinstance(client, ExecutionClient) else client.identity("T" * 43)

        if trust == "correct":
            result = request()
            if isinstance(client, ExecutionClient):
                assert result is None
            else:
                assert result.device_id == registration().identity.device_id
        else:
            with pytest.raises(CloudError) as error:
                request()
            assert error.value.code == "TLS_CERTIFICATE_INVALID"
            assert "T" * 43 not in str(error.value)
            assert origin not in str(error.value)
    finally:
        client.close()


def test_old_dpapi_and_ca_roundtrip(tls_certificates: dict[str, str], tmp_path: Path) -> None:
    store = CredentialStore(tmp_path)
    old_payload = registration().model_dump(exclude={"ca_pem"})
    store.path.write_bytes(win32crypt.CryptProtectData(json.dumps(old_payload).encode(), "test", None, None, None, 1))
    assert store.load().ca_pem is None
    updated = Registration.model_validate(old_payload | {"ca_pem": tls_certificates["ca"]})
    store.save(updated)
    assert store.load() == updated
    assert b"BEGIN CERTIFICATE" not in store.path.read_bytes()
    assert b"T" * 43 not in store.path.read_bytes()


def test_no_ca_saved_credentials_keep_old_json_shape(tmp_path: Path) -> None:
    store = CredentialStore(tmp_path)
    original = registration()
    store.save(original, create=True)
    _, plaintext = win32crypt.CryptUnprotectData(store.path.read_bytes(), None, None, None, 1)
    assert json.loads(plaintext) == original.model_dump(exclude={"ca_pem"})
    assert store.load() == original


def test_damaged_ca_in_credentials_is_read_failure(tmp_path: Path) -> None:
    store = CredentialStore(tmp_path)
    payload = registration().model_dump() | {"ca_pem": "invalid-private-material"}
    ciphertext = win32crypt.CryptProtectData(json.dumps(payload).encode(), "test", None, None, None, 1)
    store.path.write_bytes(ciphertext)
    with pytest.raises(CloudError) as error:
        store.load()
    assert error.value.code == "CREDENTIAL_READ_FAILED"
    assert "invalid-private-material" not in str(error.value)
    assert store.path.read_bytes() == ciphertext


@pytest.mark.parametrize("custom_ca", [False, True])
def test_client_never_disables_verification_or_uses_environment_proxy(
    tls_certificates: dict[str, str], monkeypatch: pytest.MonkeyPatch, custom_ca: bool,
) -> None:
    actual_client = httpx.Client
    observed: list[dict[str, Any]] = []

    def factory(**kwargs: Any) -> httpx.Client:
        observed.append(kwargs)
        return actual_client(**kwargs)

    monkeypatch.setattr(httpx, "Client", factory)
    client = DeviceClient("https://example.com", ca_pem=tls_certificates["ca"] if custom_ca else None)
    try:
        assert observed[0]["trust_env"] is False
        assert observed[0]["follow_redirects"] is False
        verification = observed[0]["verify"]
        if custom_ca:
            assert isinstance(verification, ssl.SSLContext)
            assert verification.check_hostname
            assert verification.verify_mode == ssl.CERT_REQUIRED
        else:
            assert verification is True
    finally:
        client.close()


def test_pair_uses_ca_and_stores_content(
    tls_certificates: dict[str, str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    certificate_path = tmp_path / "root-ca.pem"
    certificate_path.write_bytes(tls_certificates["ca"].encode("ascii"))
    options = _parser().parse_args(["--state-dir", str(tmp_path), "pair", "--server-url",
                                   "https://example.com", "--ca-file", str(certificate_path)])
    assert options.ca_file == certificate_path
    assert _parser().parse_args(["--state-dir", "state", "pair", "--server-url", "https://example.com"]).ca_file is None
    seen: list[str] = []

    def factory(origin: str, *, ca_pem: str) -> DeviceClient:
        seen.append(ca_pem)
        return DeviceClient(origin, ca_pem=ca_pem, transport=httpx.MockTransport(
            lambda request: httpx.Response(201, json=registration().identity.model_dump())))

    # 此用例只覆盖 CA 接线；机器级互斥由原配对测试覆盖，不干扰运行中的本机 worker。
    monkeypatch.setattr("autojobs_agent.cloud.pairing.MachineMutex", nullcontext)
    paired = pair_device(tmp_path, options.server_url, lambda: "C" * 43,
                         ca_file=options.ca_file, client_factory=factory)
    certificate_path.unlink()
    assert seen == [tls_certificates["ca"]]
    assert CredentialStore(tmp_path).load().ca_pem == tls_certificates["ca"]
    assert "ca_pem" not in paired


def test_reporter_commands_and_authorization_use_bound_ca(
    tls_certificates: dict[str, str], tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
) -> None:
    registered = Registration.model_validate(registration().model_dump() | {"ca_pem": tls_certificates["ca"]})
    CredentialStore(tmp_path).save(registered)
    seen: list[str] = []

    def factory(origin: str, *, ca_pem: str) -> ExecutionClient:
        assert origin == registered.server_url
        seen.append(ca_pem)
        return ExecutionClient(origin, ca_pem=ca_pem, transport=httpx.MockTransport(
            lambda request: httpx.Response(200, json={"authorized": True, "stop_requested": False,
                "expires_at": (datetime.now(UTC) + timedelta(minutes=1)).isoformat()})))

    reporter = DeviceReporter(tmp_path, client_factory=factory)
    reporter._registration = registered
    # 让初始化实际执行后退出；提前停止的报告器不应再创建客户端。
    monkeypatch.setattr(reporter, "report_once", reporter._stop.set)
    reporter._run()
    remote = RemoteExecution(tmp_path)
    remote._stop.set()
    monkeypatch.setattr("autojobs_agent.cloud.execution.ExecutionClient", factory)
    remote._loop()
    command = command_for(make_script_package(b"print('ok')", "main.py"))
    authorize(tmp_path, RunRequest(run_id=command.run_id, task_root=str(tmp_path), remote=command,
        manifest=TaskManifest(task_id=command.task_id, python=command.python,
                              entrypoint="main.py", queue_timeout_seconds=30)))
    assert seen == [tls_certificates["ca"]] * 3
