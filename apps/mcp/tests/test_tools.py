import asyncio
import base64
import threading
from typing import Any

import pytest
from mcp import Client

from autojobs_mcp.client import AutoJobsError
from autojobs_mcp.server import create_server

TASK = "10000000-0000-0000-0000-000000000001"
REQUEST = "20000000-0000-0000-0000-000000000002"
SECRET = "credential-must-not-appear-in-output"


class Bridge:
    """仅隔离HTTP适配边界；MCP注册、schema和协议调用均使用真实SDK。"""

    def __init__(self, response: dict[str, Any] | None = None, error: Exception | None = None):
        self.response = response if response is not None else {"id": TASK}
        self.error = error
        self.calls: list[tuple[str, str, dict[str, Any]]] = []
        self.authorizations: list[tuple[str, str]] = []

    async def authorize(self, method: str, path: str) -> None:
        self.authorizations.append((method, path))
        if self.error:
            raise self.error

    async def request(
        self, method: str, path: str, *, json: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None, content: bytes | None = None,
        content_type: str | None = None,
    ) -> dict[str, Any]:
        self.calls.append((method, path, {
            "json": json, "params": params, "content": content, "content_type": content_type,
        }))
        if self.error:
            raise self.error
        return self.response


def call(bridge: Bridge, name: str, arguments: dict[str, Any] | None = None) -> Any:
    async def scenario() -> Any:
        async with Client(create_server(bridge)) as session:
            return await session.call_tool(name, arguments)
    return asyncio.run(scenario())


def configuration() -> dict[str, Any]:
    return {
        "name": "隔离测试", "device_id": TASK, "python": r"C:\Python312\python.exe",
        "queue_timeout_seconds": 60, "timeout_seconds": 86400, "stop_grace_seconds": 10,
        "notify_success": False, "schedule_times": [], "schedule_enabled": False,
        "schedule_mode": "daily", "schedule_cron": "", "parameters": [],
    }


@pytest.mark.parametrize(("name", "arguments", "method", "path"), [
    ("list_devices", {"page": 2, "page_size": 5}, "GET", "devices"),
    ("get_device", {"device_id": TASK}, "GET", f"devices/{TASK}"),
    ("create_pairing_code", {"name": "测试电脑"}, "POST", "devices/pairing-codes"),
    ("revoke_device", {"device_id": TASK}, "POST", f"devices/{TASK}/revoke"),
    ("list_tasks", {"schedule": "enabled"}, "GET", "tasks"),
    ("get_task", {"task_id": TASK}, "GET", f"tasks/{TASK}"),
    ("create_task", {"configuration": configuration()}, "POST", "tasks"),
    ("update_task", {"task_id": TASK, "configuration": configuration()}, "PUT", f"tasks/{TASK}"),
    ("delete_task", {"task_id": TASK}, "DELETE", f"tasks/{TASK}"),
    ("list_versions", {"task_id": TASK}, "GET", f"tasks/{TASK}/versions"),
    ("run_task", {"task_id": TASK, "request_id": REQUEST}, "POST", f"tasks/{TASK}/runs"),
    ("check_environment", {"task_id": TASK, "request_id": REQUEST}, "POST", f"tasks/{TASK}/environment/check"),
    ("prepare_environment", {"task_id": TASK, "request_id": REQUEST}, "POST", f"tasks/{TASK}/environment/prepare"),
    ("list_runs", {"task_id": TASK, "operation": "check", "state": "failed"}, "GET", "runs"),
    ("get_run", {"run_id": TASK}, "GET", f"runs/{TASK}"),
    ("cancel_run", {"run_id": TASK}, "POST", f"runs/{TASK}/cancel"),
    ("stop_run", {"run_id": TASK}, "POST", f"runs/{TASK}/stop"),
    ("list_notification_channels", {}, "GET", "notifications/channels"),
    ("delete_notification_channel", {"channel_id": TASK}, "DELETE", f"notifications/channels/{TASK}"),
    ("test_notification_channel", {"channel_id": TASK}, "POST", f"notifications/channels/{TASK}/test"),
    ("list_notifications", {"page": 3, "page_size": 2}, "GET", "notifications"),
])
def test_tools_route_through_bridge(
    name: str, arguments: dict[str, Any], method: str, path: str,
) -> None:
    bridge = Bridge()
    result = call(bridge, "autojobs_" + name, arguments)
    assert not result.is_error
    assert result.structured_content == {"id": TASK}
    assert len(bridge.calls) == 1
    actual_method, actual_path, _ = bridge.calls[0]
    assert (actual_method, actual_path) == (method, path)


@pytest.mark.parametrize(("role", "data_scope"), [
    ("member", "personal"), ("admin", "personal"), ("admin", "platform"),
])
def test_session_never_returns_csrf_or_cookie(role: str, data_scope: str) -> None:
    bridge = Bridge({
        "user": {"id": TASK, "username": "fixture", "role": role},
        "access_profile": "readonly", "data_scope": data_scope,
        "expires_at": "2026-12-01T00:00:00Z",
        "csrf_token": SECRET, "cookie": SECRET,
    })
    result = call(bridge, "autojobs_session")
    assert not result.is_error and SECRET not in result.model_dump_json()
    assert result.structured_content["access_profile"] == "readonly"
    assert result.structured_content["data_scope"] == data_scope
    assert result.structured_content["user"]["role"] == role


def test_overview_reads_both_aggregates() -> None:
    bridge = Bridge()
    result = call(bridge, "autojobs_overview")
    assert not result.is_error
    assert [(method, path) for method, path, _ in bridge.calls] == [
        ("GET", "overview"), ("GET", "task-overview"),
    ]


def test_upload_preserves_bytes_and_returns_version_directly() -> None:
    source = b"raise RuntimeError('not executed')\n"
    bridge = Bridge({"id": TASK, "sha256": "0" * 64, "filename": "main.py"})
    result = call(bridge, "autojobs_upload_version", {
        "task_id": TASK, "filename": "main.py", "content_base64": base64.b64encode(source).decode(),
    })
    assert not result.is_error and result.structured_content == bridge.response
    method, path, sent = bridge.calls[0]
    assert (method, path) == ("POST", f"tasks/{TASK}/versions")
    assert sent["content"] == source
    assert sent["params"] == {"filename": "main.py"}
    assert sent["content_type"] == "application/octet-stream"
    assert bridge.authorizations == [("POST", f"tasks/{TASK}/versions")]


def test_upload_rejects_scope_before_decoding(monkeypatch: pytest.MonkeyPatch) -> None:
    def forbidden_decode(filename: str, payload: str) -> tuple[bytes, str]:
        raise AssertionError("未授权时不应读取或解码内容")

    monkeypatch.setattr("autojobs_mcp.task_tools.decode_package", forbidden_decode)
    bridge = Bridge(error=AutoJobsError("MCP_SCOPE_DENIED", "该操作不在授权范围。", 403))
    result = call(bridge, "autojobs_upload_version", {
        "task_id": TASK, "filename": "main.py", "content_base64": "invalid-but-not-decoded",
    })
    assert result.is_error and "MCP_SCOPE_DENIED" in result.model_dump_json()
    assert not bridge.calls
    assert bridge.authorizations == [("POST", f"tasks/{TASK}/versions")]


def test_upload_decode_does_not_block_other_tools(monkeypatch: pytest.MonkeyPatch) -> None:
    entered, release = threading.Event(), threading.Event()
    event_loop_thread = threading.get_ident()
    worker_threads: list[int] = []

    def delayed_decode(filename: str, payload: str) -> tuple[bytes, str]:
        worker_threads.append(threading.get_ident())
        entered.set()
        if not release.wait(5):
            raise AssertionError("测试未释放解码线程")
        return b"pass", "application/octet-stream"

    monkeypatch.setattr("autojobs_mcp.task_tools.decode_package", delayed_decode)
    bridge = Bridge()

    async def scenario() -> None:
        async with Client(create_server(bridge)) as client:
            upload = asyncio.create_task(client.call_tool("autojobs_upload_version", {
                "task_id": TASK, "filename": "main.py", "content_base64": "cGFzcw==",
            }))
            try:
                assert await asyncio.to_thread(entered.wait, 2)
                result = await asyncio.wait_for(
                    client.call_tool("autojobs_get_task", {"task_id": TASK}), timeout=2
                )
                assert not result.is_error
                assert not upload.done()
            finally:
                release.set()
            assert not (await upload).is_error

    asyncio.run(scenario())
    assert worker_threads and worker_threads[0] != event_loop_thread
    assert [method for method, _, _ in bridge.calls] == ["GET", "POST"]


def test_upload_rechecks_authorization_after_decode(monkeypatch: pytest.MonkeyPatch) -> None:
    bridge = Bridge()

    def revoke_while_decoding(filename: str, payload: str) -> tuple[bytes, str]:
        bridge.error = AutoJobsError("MCP_TOKEN_INVALID", "令牌已失效。", 401)
        return b"pass", "application/octet-stream"

    monkeypatch.setattr("autojobs_mcp.task_tools.decode_package", revoke_while_decoding)
    result = call(bridge, "autojobs_upload_version", {
        "task_id": TASK, "filename": "main.py", "content_base64": "cGFzcw==",
    })
    assert result.is_error and "MCP_TOKEN_INVALID" in result.model_dump_json()
    assert bridge.authorizations == [("POST", f"tasks/{TASK}/versions")]
    assert len(bridge.calls) == 1


@pytest.mark.parametrize("parameters", [None, [], [{"name": "path", "kind": "output_directory", "value": r"D:\output"}]])
def test_run_parameter_absence_and_explicit_empty_are_different(parameters: Any) -> None:
    bridge = Bridge()
    result = call(bridge, "autojobs_run_task", {
        "task_id": TASK, "request_id": REQUEST, "parameters": parameters,
    })
    assert not result.is_error
    sent = bridge.calls[0][2]["json"]
    assert sent["request_id"] == REQUEST
    if parameters is None:
        assert "parameters" not in sent
    else:
        assert sent["parameters"] == parameters


def test_notification_secrets_are_unwrapped_only_for_bridge() -> None:
    bridge = Bridge({"id": TASK, "webhook_configured": True, "secret_configured": True})
    result = call(bridge, "autojobs_create_notification_channel", {
        "name": "fixture", "webhook": "https://example.invalid/" + SECRET, "secret": SECRET,
    })
    assert not result.is_error and SECRET not in result.model_dump_json()
    assert bridge.calls[0][2]["json"] == {
        "name": "fixture", "webhook": "https://example.invalid/" + SECRET,
        "secret": SECRET, "enabled": True,
    }


def test_editing_channel_does_not_reset_secrets() -> None:
    bridge = Bridge()
    result = call(bridge, "autojobs_update_notification_channel", {
        "channel_id": TASK, "name": "renamed", "enabled": False,
    })
    assert not result.is_error
    assert bridge.calls[0][2]["json"] == {"name": "renamed", "enabled": False}
    result = call(bridge, "autojobs_update_notification_channel", {
        "channel_id": TASK, "name": "renamed", "enabled": True, "clear_secret": True,
    })
    assert not result.is_error
    assert bridge.calls[1][2]["json"] == {"name": "renamed", "enabled": True, "secret": ""}


@pytest.mark.parametrize(("name", "arguments"), [
    ("get_task", {"task_id": "invalid-" + SECRET}),
    ("list_tasks", {"page": "1"}),
    ("list_tasks", {"page_size": 101}),
    ("list_tasks", {"schedule": SECRET}),
    ("list_tasks", {"unexpected": SECRET}),
    ("create_notification_channel", {"name": "fixture", "webhook": {"secret": SECRET}}),
    ("create_notification_channel", {"name": "fixture", "webhook": SECRET, "enabled": "false"}),
    ("update_notification_channel", {"channel_id": TASK, "name": "fixture", "enabled": True, "secret": SECRET, "clear_secret": True}),
    ("check_environment", {"task_id": TASK, "request_id": REQUEST, "parameters": []}),
    ("upload_version", {"task_id": TASK, "filename": "../secret.py", "content_base64": SECRET}),
])
def test_invalid_input_is_error_without_secret_echo(
    name: str, arguments: dict[str, Any], caplog: pytest.LogCaptureFixture,
) -> None:
    bridge = Bridge()
    result = call(bridge, "autojobs_" + name, arguments)
    assert result.is_error and not bridge.calls
    assert SECRET not in result.model_dump_json()
    assert SECRET not in caplog.text


def test_safe_bridge_failure_is_error_and_never_retried() -> None:
    bridge = Bridge(error=AutoJobsError("REQUEST_OUTCOME_UNKNOWN", "请查询中台记录确认。", 504))
    result = call(bridge, "autojobs_create_task", {"configuration": configuration()})
    assert result.is_error and len(bridge.calls) == 1
    assert "REQUEST_OUTCOME_UNKNOWN" in result.model_dump_json()


def test_unexpected_failure_does_not_leak_exception(
    caplog: pytest.LogCaptureFixture,
) -> None:
    bridge = Bridge(error=RuntimeError(SECRET))
    result = call(bridge, "autojobs_get_task", {"task_id": TASK})
    assert result.is_error and "INTERNAL_TOOL_ERROR" in result.model_dump_json()
    assert SECRET not in result.model_dump_json() and SECRET not in caplog.text


def test_tool_catalog_schema_annotations_and_resource() -> None:
    async def scenario() -> None:
        async with Client(create_server(Bridge())) as client:
            tools = {tool.name: tool for tool in (await client.list_tools()).tools}
            assert len(tools) == 26
            for name, tool in tools.items():
                assert tool.input_schema["additionalProperties"] is False
                assert tool.annotations is not None and tool.annotations.open_world_hint is True
                if name.startswith(("autojobs_get_", "autojobs_list_")) or name in {"autojobs_session", "autojobs_overview"}:
                    assert tool.annotations.read_only_hint is True
                else:
                    assert tool.annotations.read_only_hint is False
            assert tools["autojobs_upload_version"].annotations.idempotent_hint is False
            assert tools["autojobs_upload_version"].annotations.destructive_hint is True
            assert tools["autojobs_run_task"].annotations.idempotent_hint is True
            assert tools["autojobs_run_task"].annotations.destructive_hint is True
            assert tools["autojobs_prepare_environment"].annotations.destructive_hint is True
            assert tools["autojobs_test_notification_channel"].annotations.idempotent_hint is False
            assert tools["autojobs_delete_task"].annotations.destructive_hint is True
            webhook = tools["autojobs_create_notification_channel"].input_schema["properties"]["webhook"]
            assert webhook["type"] == "string" and webhook["writeOnly"] is True
            resource = await client.read_resource("autojobs://workflow")
            assert "Asia/Shanghai" in resource.contents[0].text
    asyncio.run(scenario())


@pytest.mark.parametrize("value", [True, "300", 59, 86401, 300.5])
def test_offline_delay_rejects_invalid_input(value: Any) -> None:
    bridge = Bridge()
    response = call(bridge, "autojobs_update_notification_channel", {
        "channel_id": TASK, "name": "robot", "enabled": True, "offline_delay_seconds": value,
    })
    assert response.is_error and not bridge.calls


def test_offline_delay_optional_update_preserved_and_explicit_forwarded() -> None:
    bridge = Bridge()
    for extra in ({}, {"offline_delay_seconds": 600}):
        response = call(bridge, "autojobs_update_notification_channel", {
            "channel_id": TASK, "name": "robot", "enabled": True, **extra,
        })
        assert not response.is_error
        assert bridge.calls[-1][2]["json"] == {"name": "robot", "enabled": True, **extra}
