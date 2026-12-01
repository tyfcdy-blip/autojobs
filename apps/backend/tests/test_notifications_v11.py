"""检查静默及Markdown通知；真实PG状态，只有钉钉接收网络用Mock。"""

import json
from datetime import UTC, datetime

import httpx
import pytest
from conftest import Clock
from cryptography.fernet import Fernet
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import SecretStr
from test_platform import authorize, setup_task, submit

from autojobs.control import tick
from autojobs.persistence.operations import Notification, Run
from autojobs.services.notification_format import markdown_payload, run_message
from autojobs.services.notifications import notify_run, redact, send_one


def test_markdown_summary_omits_protocol_and_escapes_business_text() -> None:
    message = run_message(
        task_name="业务 [假链接](https://example.invalid)",
        device_name="电脑01",
        run_id="test-run",
        state="failed",
        source="schedule",
        operation="run",
        now=datetime(2026, 11, 28, tzinfo=UTC),
        message="登录失败 token=private-value",
        result=redact(
            {
                "protocol_version": "0.1",
                "message": "重复说明",
                "error": {
                    "code": "BUSINESS_ERROR",
                    "exception_type": "RuntimeError",
                    "token": "secret",
                },
                "result": {"completed": 2, "failed": 1},
            }
        ),
        error_code=None,
    )
    payload = markdown_payload(redact(message))
    assert payload["msgtype"] == "markdown"
    text = payload["markdown"]["text"]
    assert "2026-11-28 08:00:00" in text and "任务异常 · 失败" in text
    assert "完成数：2" in text and "失败数：1" in text
    assert "protocol_version" not in text and "重复说明" not in text
    assert "private-value" not in text and "secret" not in text
    assert "[假链接](" not in text and "test-run" in text


def test_markdown_has_utf8_byte_limit_and_old_notice_is_safe() -> None:
    payload = markdown_payload("### AutoJobs · 异常\n" + "汉" * 9000)
    assert len(payload["markdown"]["text"].encode()) <= 3500
    assert "完整信息" in payload["markdown"]["text"]
    legacy = markdown_payload("[恶意](https://example.invalid)\n## 标题")
    assert "[恶意](" not in legacy["markdown"]["text"]


@pytest.mark.parametrize(
    "state",
    ["succeeded", "failed", "queue_expired", "timed_out", "reconciling", "cancelled", "stopped"],
)
def test_all_check_outcomes_are_silent(
    client: TestClient, app: FastAPI, clock: Clock, state: str
) -> None:
    task, _ = setup_task(client)
    record = submit(client, task, "check")
    with app.state.database.sessions() as db:
        run = db.get(Run, record["id"])
        assert run
        run.state = state
        notify_run(db, run, clock())
        db.commit()
    assert client.get("/api/notifications").json()["total"] == 0


def test_offline_check_keeps_device_notice_without_check_notice(
    client: TestClient, app: FastAPI, clock: Clock
) -> None:
    task, headers = setup_task(client)
    record = submit(client, task, "check")
    authorize(client, headers, record)
    clock.advance(61)
    tick(app.state.database, app.state.settings, clock(), deliver=False)
    notices = client.get("/api/notifications").json()["items"]
    assert len(notices) == 1 and notices[0]["kind"] == "device_offline"
    assert client.get(f"/api/runs/{record['id']}").json()["state"] == "reconciling"


def test_sender_posts_markdown_and_keeps_receipt_policy(
    client: TestClient, app: FastAPI, clock: Clock
) -> None:
    task, _ = setup_task(client)
    app.state.settings.notification_key = SecretStr(Fernet.generate_key().decode())
    response = client.post(
        "/api/notifications/channels",
        json={
            "name": "synthetic",
            "webhook": "https://oapi.dingtalk.com/robot/send?access_token=" + "a" * 64,
        },
    )
    assert response.status_code == 201
    record = submit(client, task)
    with app.state.database.sessions() as db:
        run = db.get(Run, record["id"])
        assert run
        run.state, run.message = "failed", "业务失败"
        notify_run(db, run, clock())
        db.commit()
    bodies = []

    def receiver(request: httpx.Request) -> httpx.Response:
        bodies.append(json.loads(request.content))
        return httpx.Response(200, json={"errcode": 0})

    with app.state.database.sessions() as db:
        assert send_one(db, app.state.settings, clock(), httpx.MockTransport(receiver))
    assert bodies[0]["msgtype"] == "markdown" and "text" not in bodies[0]
    assert "测试执行电脑" in bodies[0]["markdown"]["text"]
    assert client.get("/api/notifications").json()["items"][0]["state"] == "sent"


def test_pre_upgrade_check_notice_is_suppressed_without_network(
    client: TestClient, app: FastAPI, clock: Clock
) -> None:
    task, _ = setup_task(client)
    record = submit(client, task, "check")
    with app.state.database.sessions() as db:
        db.add(
            Notification(
                event_key="synthetic-legacy-check",
                run_id=record["id"],
                kind="failed",
                state="pending",
                message="旧版检查失败通知",
                created_at=clock(),
                next_attempt_at=clock(),
            )
        )
        db.commit()

    def unexpected_network(request: httpx.Request) -> httpx.Response:
        pytest.fail("环境检查不得向外部发送通知")

    with app.state.database.sessions() as db:
        assert send_one(db, app.state.settings, clock(), httpx.MockTransport(unexpected_network))
        assert not send_one(
            db, app.state.settings, clock(), httpx.MockTransport(unexpected_network)
        )
    notice = client.get("/api/notifications").json()["items"][0]
    assert notice["state"] == "suppressed"
    assert notice["attempts"] == 0 and notice["sent_at"] is None
    assert notice["next_attempt_at"] is None
