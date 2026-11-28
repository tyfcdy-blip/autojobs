from __future__ import annotations

import json

import httpx
import pytest
from autojobs_protocol.models import Heartbeat

from autojobs_agent.cloud.client import DeviceClient, machine_info
from autojobs_agent.cloud.errors import CloudError
from autojobs_agent.cloud.origin import server_origin


@pytest.mark.parametrize("value", [
    "http://example.com", "http://192.168.1.2", "https://user:pass@example.com",
    "https://example.com/../api", "https://example.com?secret=1", "https://example.com#token",
    "https://example.com?", "https://example.com#", "ftp://127.0.0.1", "https://example.com:0",
    "https://example.com:65536", "https://example.com/\n", "https://example.com\\@evil.invalid",
    "https://example.com/autojobs//", "https://example.com/a/./b", "https://example.com/a/../b",
    "https://example.com/%61ut<jobs", "https://example.com/%2fapi", "https://example.com/a%252fb",
    "https://example.com/自动化", "https://example.com/autojobs;other", "https://example.com/autojobs\x7f",
])
def test_unsafe_origins_rejected(value: str) -> None:
    with pytest.raises(CloudError) as caught:
        server_origin(value)
    assert caught.value.code == "INVALID_SERVER_URL"
    assert "secret=1" not in str(caught.value)


@pytest.mark.parametrize("value", ["https://example.com", "http://127.0.0.1:8765", "http://[::1]:8765", "http://localhost",
                                 "https://example.com/autojobs", "https://example.com/team/AutoJobs-1",
                                 "http://127.0.0.1:8765/autojobs"])
def test_allowed_origins(value: str) -> None:
    assert server_origin(value + "/") == value


def test_redirect_never_receives_credentials() -> None:
    calls: list[httpx.Request] = []

    def redirect(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(307, headers={"location": "https://other.invalid/capture"})

    client = DeviceClient("https://example.com", transport=httpx.MockTransport(redirect))
    try:
        with pytest.raises(CloudError) as caught:
            client.identity("T" * 43)
        assert caught.value.code == "REDIRECT_REJECTED"
        assert len(calls) == 1
        assert calls[0].url.host == "example.com"
    finally:
        client.close()


@pytest.mark.parametrize("status,code", [(401, "DEVICE_UNAUTHORIZED"), (409, "HEARTBEAT_CONFLICT"), (500, "SERVER_REJECTED")])
def test_server_errors_do_not_echo_response(status: int, code: str) -> None:
    client = DeviceClient("http://127.0.0.1", transport=httpx.MockTransport(
        lambda request: httpx.Response(status, text="sensitive server body token")))
    try:
        with pytest.raises(CloudError) as caught:
            client.identity("T" * 43)
        assert caught.value.code == code
        assert "sensitive" not in str(caught.value)
    finally:
        client.close()


def test_timeout_single_attempt_and_safe_error() -> None:
    attempts = 0

    def timeout(request: httpx.Request) -> httpx.Response:
        nonlocal attempts
        attempts += 1
        assert request.extensions["timeout"] == {"connect": 5, "read": 10, "write": 5, "pool": 5}
        raise httpx.ReadTimeout("sensitive request detail", request=request)

    client = DeviceClient("https://example.com", transport=httpx.MockTransport(timeout))
    try:
        with pytest.raises(CloudError) as caught:
            client.identity("T" * 43)
        assert caught.value.code == "NETWORK_TIMEOUT"
        assert attempts == 1
        assert "sensitive" not in str(caught.value)
    finally:
        client.close()


@pytest.mark.parametrize("payload", [b"x" * 65_537, b'{"device_token":"sensitive token"}'])
def test_invalid_response_bounded_and_redacted(payload: bytes) -> None:
    client = DeviceClient("http://127.0.0.1", transport=httpx.MockTransport(
        lambda request: httpx.Response(200, content=payload)))
    try:
        with pytest.raises(CloudError) as caught:
            client.identity("T" * 43)
        assert caught.value.code == "INVALID_RESPONSE"
        assert "sensitive" not in str(caught.value)
    finally:
        client.close()


def test_heartbeat_receipt_must_match_and_payload_has_no_business_results() -> None:
    heartbeat = Heartbeat(protocol_version="0.1", sequence=5, worker_online=True,
                          active_run=None, machine=machine_info())

    def respond(request: httpx.Request) -> httpx.Response:
        assert json.loads(request.content) == heartbeat.model_dump()
        return httpx.Response(200, json={"accepted_sequence": 4, "received_at": "2026-11-20T00:00:00Z", "heartbeat_interval_seconds": 15})

    client = DeviceClient("http://127.0.0.1", transport=httpx.MockTransport(respond))
    try:
        with pytest.raises(CloudError) as caught:
            client.heartbeat("T" * 43, heartbeat)
        assert caught.value.code == "INVALID_RESPONSE"
    finally:
        client.close()
