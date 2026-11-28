"""共享协议边界验证，不用伪造网络或数据库结果替代两端集成。"""

import json

import pytest
from pydantic import ValidationError

from autojobs_protocol.models import (
    MAX_SEQUENCE,
    ActiveRun,
    DeviceIdentity,
    Heartbeat,
    HeartbeatReceipt,
    MachineInfo,
    RegisterRequest,
    RegisterResponse,
)


def machine_payload() -> dict[str, str]:
    return {
        "hostname": "TEST-PC-01",
        "os_version": "Windows test",
        "python_version": "3.12.7",
        "agent_version": "0.2.0",
    }


def test_heartbeat_json_roundtrip_preserves_activity() -> None:
    heartbeat = Heartbeat(
        protocol_version="0.1", sequence=1, worker_online=True, machine=MachineInfo(**machine_payload()),
        active_run=ActiveRun(run_id="synthetic-01", task_id="测试任务", state="running"),
    )
    assert Heartbeat.model_validate_json(heartbeat.model_dump_json()) == heartbeat


@pytest.mark.parametrize("invalid", [0, -1, True, "1", 1.5, MAX_SEQUENCE + 1])
def test_sequence_rejects_out_of_range_or_coercion(invalid: object) -> None:
    with pytest.raises(ValidationError):
        Heartbeat.model_validate({
            "protocol_version": "0.1", "sequence": invalid, "worker_online": True,
            "active_run": None, "machine": machine_payload(),
        })


@pytest.mark.parametrize("mutation", [
    {"protocol_version": "2"}, {"worker_online": "false"},
    {"active_run": {"run_id": "r", "task_id": "t", "state": "succeeded"}},
    {"device_id": "client-must-not-choose-target"},
    {"result": {"private": "must-not-be-uploaded"}},
])
def test_unknown_fields_and_non_activity_are_rejected(mutation: dict[str, object]) -> None:
    payload = {"protocol_version": "0.1", "sequence": 1, "worker_online": False,
               "active_run": None, "machine": machine_payload(), **mutation}
    with pytest.raises(ValidationError):
        Heartbeat.model_validate_json(json.dumps(payload))


@pytest.mark.parametrize("hostname", ["", "   ", "line\nbreak", "nul\0", "x" * 129, "\ud800"])
def test_machine_text_is_bounded_and_not_log_control(hostname: str) -> None:
    with pytest.raises(ValidationError):
        MachineInfo.model_validate({**machine_payload(), "hostname": hostname})


@pytest.mark.parametrize("code", ["", "short", "x" * 44, "x" * 42 + " "])
def test_pairing_secret_shape_is_strict(code: str) -> None:
    with pytest.raises(ValidationError):
        RegisterRequest.model_validate({"pairing_code": code, "machine": machine_payload()})


def test_valid_registration_and_identity() -> None:
    response = RegisterResponse.model_validate({
        "device_id": "00000000-0000-4000-8000-000000000001", "device_token": "a" * 43,
        "device_name": "测试电脑", "heartbeat_interval_seconds": 15, "offline_after_seconds": 60,
    })
    identity = DeviceIdentity.model_validate({
        **response.model_dump(exclude={"device_token"}), "last_sequence": 0,
    })
    assert identity.device_name == "测试电脑"


@pytest.mark.parametrize("stamp", [
    "not-a-valid-timestamp", "2026-11-20T00:00:00.000", "2026-11-20T00:00:00+08:00",
])
def test_receipt_requires_real_utc(stamp: str) -> None:
    with pytest.raises(ValidationError):
        HeartbeatReceipt(accepted_sequence=1, received_at=stamp, heartbeat_interval_seconds=15)


def test_receipt_accepts_utc() -> None:
    assert HeartbeatReceipt(
        accepted_sequence=1, received_at="2026-11-20T00:00:00+00:00",
        heartbeat_interval_seconds=15,
    ).accepted_sequence == 1


def test_protocol_version_must_be_explicit() -> None:
    with pytest.raises(ValidationError):
        Heartbeat.model_validate({
            "sequence": 1, "worker_online": True, "active_run": None, "machine": machine_payload(),
        })
