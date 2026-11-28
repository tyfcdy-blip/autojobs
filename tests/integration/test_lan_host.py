"""局域网设备入口的路径隔离、故障和证书边界测试。"""

from __future__ import annotations

import asyncio
import json
import ssl
import sys
from pathlib import Path

import httpx
import pytest
from cryptography import x509
from fastapi.testclient import TestClient
from starlette.requests import Request

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "scripts"))
from lan_host import (
    MAX_REQUEST_BYTES,
    create_gateway,
    provision,
    validate_host,
    validate_upstream,
)


class BytesStream(httpx.AsyncByteStream):
    async def __aiter__(self):
        yield b'{"accepted":true}'


@pytest.mark.parametrize("path,method", [
    ("/api/auth/login", "POST"), ("/api/tasks", "GET"), ("/docs", "GET"),
    ("/api/agent/../tasks", "GET"), ("/api/agent/%2e%2e/tasks", "GET"),
    ("/api/agent/register", "DELETE"), ("/api/agent/commands/", "GET"),
])
def test_management_paths_never_forwarded(path, method):
    def unexpected(request):
        raise AssertionError("拒绝的请求不应到达上游")
    with TestClient(create_gateway("http://127.0.0.1:8000",
                                   transport=httpx.MockTransport(unexpected))) as client:
        assert client.request(method, path).status_code == 404


@pytest.mark.parametrize("path,method", [
    ("/api/agent/self", "GET"), ("/api/agent/heartbeat", "POST"),
    ("/api/agent/register", "POST"), ("/api/agent/commands", "GET"),
    ("/api/agent/packages/00000000-0000-4000-8000-000000000001", "GET"),
    ("/api/agent/runs/00000000-0000-4000-8000-000000000001/events", "POST"),
    ("/api/agent/runs/00000000-0000-4000-8000-000000000001/authorize", "POST"),
    ("/api/agent/runs/00000000-0000-4000-8000-000000000001", "GET"),
])
def test_device_protocol_and_secret_header_isolation(path, method):
    def upstream(request):
        assert request.url.path == path
        assert request.headers["authorization"] == "Bearer isolated-test"
        for header in ("cookie", "origin", "x-forwarded-for"):
            assert header not in request.headers
        return httpx.Response(200, stream=BytesStream(), headers={
            "content-type": "application/json", "set-cookie": "must-not-leak=1"})
    with TestClient(create_gateway("http://127.0.0.1:8000",
                                   transport=httpx.MockTransport(upstream))) as client:
        response = client.request(method, path, headers={
            "Authorization": "Bearer isolated-test", "Cookie": "local-session=secret",
            "Origin": "http://unexpected.invalid", "X-Forwarded-For": "untrusted",
        })
        assert response.status_code == 200
        assert response.json() == {"accepted": True}
        assert "set-cookie" not in response.headers


def test_request_limit_is_enforced_before_forwarding():
    def unexpected(request):
        raise AssertionError("超额请求不应到达上游")
    with TestClient(create_gateway("http://127.0.0.1:8000",
                                   transport=httpx.MockTransport(unexpected))) as client:
        response = client.post("/api/agent/register", content=b"a" * (MAX_REQUEST_BYTES + 1))
        assert response.status_code == 413


def test_upstream_failure_is_bounded_and_sanitized():
    def unavailable(request):
        raise httpx.ConnectError("secret-upstream-detail", request=request)
    with TestClient(create_gateway("http://127.0.0.1:8000",
                                   transport=httpx.MockTransport(unavailable))) as client:
        for path in ("/health", "/api/agent/self"):
            response = client.get(path)
            assert response.status_code == 503
            assert "secret" not in response.text


@pytest.mark.parametrize("upstream", ["http://example.com:8000", "http://127.0.0.1",
                                     "http://secret@127.0.0.1:8000", "http://127.0.0.1:8000/api"])
def test_upstream_is_explicit_loopback(upstream):
    with pytest.raises(ValueError):
        validate_upstream(upstream)


@pytest.mark.parametrize("host", ["0.0.0.0", "127.0.0.1", "169.254.1.1", "8.8.8.8", "::1"])
def test_only_lan_bind_addresses(host):
    with pytest.raises(ValueError):
        validate_host(host)


def test_provision_idempotent_and_ca_private_key_never_written(tmp_path):
    provision(tmp_path, "192.168.1.5", 8443, "http://127.0.0.1:8000")
    before = {path.name: path.read_bytes() for path in tmp_path.iterdir()}
    provision(tmp_path, "192.168.1.5", 8443, "http://127.0.0.1:8000")
    assert before == {path.name: path.read_bytes() for path in tmp_path.iterdir()}
    assert set(before) == {"server-key.pem", "server.pem", "root-ca.pem", "host-config.json"}
    assert b"PRIVATE KEY" not in before["root-ca.pem"]
    certificate = x509.load_pem_x509_certificate(before["server.pem"])
    san = certificate.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    assert str(san.get_values_for_type(x509.IPAddress)[0]) == "192.168.1.5"
    ssl.create_default_context(cadata=before["root-ca.pem"].decode("ascii"))
    assert json.loads(before["host-config.json"])["port"] == 8443
    with pytest.raises(ValueError, match="已有入口配置不同"):
        provision(tmp_path, "192.168.1.6", 8443, "http://127.0.0.1:8000")
    assert before == {path.name: path.read_bytes() for path in tmp_path.iterdir()}


def test_partial_certificate_directory_never_overwritten(tmp_path):
    (tmp_path / "root-ca.pem").write_text("existing", encoding="ascii")
    with pytest.raises(ValueError, match="不完整"):
        provision(tmp_path, "192.168.1.5", 8443, "http://127.0.0.1:8000")
    assert (tmp_path / "root-ca.pem").read_text() == "existing"


def test_encoded_upstream_response_rejected_and_closed():
    stream = BytesStream()
    responses = []

    def upstream(request):
        assert request.headers["accept-encoding"] == "identity"
        response = httpx.Response(200, stream=stream, headers={"content-encoding": "gzip"})
        responses.append(response)
        return response
    with TestClient(create_gateway("http://127.0.0.1:8000",
                                   transport=httpx.MockTransport(upstream))) as client:
        assert client.get("/api/agent/self").status_code == 502
    assert responses[0].is_closed


def test_broken_upstream_stream_always_closed():
    class BrokenStream(httpx.AsyncByteStream):
        closed = False

        async def __aiter__(self):
            yield b"prefix"
            raise httpx.ReadError("test interrupted stream")

        async def aclose(self):
            self.closed = True

    stream = BrokenStream()
    with (
        TestClient(create_gateway("http://127.0.0.1:8000", transport=httpx.MockTransport(
            lambda request: httpx.Response(200, stream=stream)))) as client,
        pytest.raises(httpx.ReadError),
    ):
        client.get("/api/agent/self")
    assert stream.closed


def test_slow_request_body_has_total_deadline(monkeypatch):
    monkeypatch.setattr("lan_host.MAX_REQUEST_SECONDS", 0.01)

    def unexpected(request):
        raise AssertionError("未完成的请求不应到达上游")

    async def run():
        app = create_gateway("http://127.0.0.1:8000", transport=httpx.MockTransport(unexpected))
        async with app.router.lifespan_context(app):
            async def slow_receive():
                await asyncio.sleep(1)
                return {"type": "http.request", "body": b"", "more_body": True}
            request = Request({"type": "http", "method": "POST", "path": "/api/agent/register",
                               "headers": [], "server": ("test", 80), "scheme": "https",
                               "query_string": b"", "app": app}, slow_receive)
            response = await app.routes[0].endpoint(request, "api/agent/register")
            assert response.status_code == 408
    asyncio.run(run())
