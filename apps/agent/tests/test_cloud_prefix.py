"""根路径与应用前缀共用现有协议；只替换 HTTP 对端，不替换请求路径生成。"""

from pathlib import Path

import httpx
import pytest
from autojobs_protocol.models import Heartbeat, RegisterRequest
from test_cloud_credentials import registration

from autojobs_agent.cloud.client import DeviceClient, machine_info
from autojobs_agent.cloud.credentials import CredentialStore, Registration
from autojobs_agent.cloud.execution_client import ExecutionClient
from autojobs_agent.cloud.state import ConnectionState


@pytest.mark.parametrize("prefix", ["", "/autojobs", "/team/jobs"])
def test_all_device_and_execution_routes_preserve_prefix(prefix: str) -> None:
    identity = registration().identity
    paths: list[str] = []

    def respond(request: httpx.Request) -> httpx.Response:
        paths.append(request.url.path)
        assert request.url.host == "example.invalid"
        assert request.url.path.startswith(prefix + "/api/agent/")
        route = request.url.path.removeprefix(prefix)
        if route == "/api/agent/register":
            assert "Authorization" not in request.headers
            return httpx.Response(201, json=identity.model_dump())
        assert request.headers["Authorization"] == "Bearer " + "T" * 43
        if route == "/api/agent/self":
            return httpx.Response(200, json=identity.model_dump(exclude={"device_token"}) | {"last_sequence": 0})
        if route == "/api/agent/heartbeat":
            return httpx.Response(200, json={"accepted_sequence": 1, "received_at": "2026-11-23T00:00:00Z", "heartbeat_interval_seconds": 15})
        if route == "/api/agent/commands":
            return httpx.Response(200, json={"command": None})
        if "/packages/" in route:
            return httpx.Response(200, content=b"synthetic package")
        return httpx.Response(200, json={"accepted": True})

    client = ExecutionClient("https://example.invalid" + prefix + "/", transport=httpx.MockTransport(respond))
    try:
        client.register(RegisterRequest(pairing_code="C" * 43, machine=machine_info()))
        client.identity("T" * 43)
        client.heartbeat("T" * 43, Heartbeat(protocol_version="0.1", sequence=1, worker_online=True, active_run=None, machine=machine_info()))
        assert client.command("T" * 43) is None
        assert client.exchange("GET", "/api/agent/packages/version", "T" * 43, binary=True) == b"synthetic package"
        client.exchange("POST", "/api/agent/runs/run/authorize", "T" * 43, payload={})
        client.exchange("GET", "/api/agent/runs/run", "T" * 43)
        client.exchange("POST", "/api/agent/runs/run/events", "T" * 43, payload={"sequence": 1})
    finally:
        client.close()
    assert paths == [prefix + "/api/agent/" + route for route in (
        "register", "self", "heartbeat", "commands", "packages/version",
        "runs/run/authorize", "runs/run", "runs/run/events",
    )]


@pytest.mark.windows
@pytest.mark.parametrize("url", ["https://example.invalid", "https://example.invalid/autojobs/"])
def test_prefix_identity_survives_dpapi_and_status_reload(tmp_path: Path, url: str) -> None:
    original = Registration.model_validate(registration().model_dump() | {"server_url": url})
    CredentialStore(tmp_path).save(original, create=True)
    loaded = CredentialStore(tmp_path).load()
    assert loaded.server_url == url.rstrip("/")
    assert loaded.identity == original.identity
    assert loaded.ca_pem is None
    state = ConnectionState(status="paired", server_url=url, updated_at=1)
    assert ConnectionState.model_validate_json(state.model_dump_json()).server_url == url.rstrip("/")


def test_prefix_redirect_does_not_send_credentials_to_other_application() -> None:
    calls: list[httpx.Request] = []

    def redirect(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        return httpx.Response(302, headers={"location": "/another-app/api/agent/self"})

    from autojobs_agent.cloud.errors import CloudError
    client = DeviceClient("https://example.invalid/autojobs", transport=httpx.MockTransport(redirect))
    try:
        with pytest.raises(CloudError, match="重定向"):
            client.identity("T" * 43)
        assert len(calls) == 1
        assert calls[0].url.path == "/autojobs/api/agent/self"
    finally:
        client.close()
