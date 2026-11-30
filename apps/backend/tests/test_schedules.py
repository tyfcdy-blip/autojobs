"""上海时区五段 Cron 的边界、日周语义与旧每日兼容。"""

from datetime import UTC, datetime

import pytest

from autojobs.api.operation_models import TaskInput
from autojobs.services.schedules import next_cron, next_schedule, next_time, validate_cron


@pytest.mark.parametrize(
    ("expression", "after", "expected"),
    [
        ("0 9 * * 1-5", "2026-11-20T00:00:00+00:00", "2026-11-20T01:00:00+00:00"),
        ("0 9 * * 1-5", "2026-11-20T01:00:00+00:00", "2026-11-23T01:00:00+00:00"),
        ("*/30 * * * *", "2026-11-20T01:00:01+00:00", "2026-11-20T01:30:00+00:00"),
        ("0 0 * * *", "2026-11-20T15:59:59+00:00", "2026-11-20T16:00:00+00:00"),
        ("0 9 1 * *", "2026-11-20T01:00:00+00:00", "2026-12-01T01:00:00+00:00"),
        ("0 9 * * 0", "2026-11-20T01:00:00+00:00", "2026-11-22T01:00:00+00:00"),
        ("0 9 * * 7", "2026-11-20T01:00:00+00:00", "2026-11-22T01:00:00+00:00"),
        ("0 9 1 * 1", "2026-11-20T01:00:00+00:00", "2026-11-23T01:00:00+00:00"),
        ("0 9 1 * 1", "2026-11-30T01:00:00+00:00", "2026-12-01T01:00:00+00:00"),
        ("0 0 29 2 *", "2026-11-20T01:00:00+00:00", "2028-02-28T16:00:00+00:00"),
        ("0 0 29 2 *", "2096-03-01T00:00:00+00:00", "2104-02-28T16:00:00+00:00"),
        ("5/20 9-10 * * *", "2026-11-20T01:05:00+00:00", "2026-11-20T01:25:00+00:00"),
        ("0,15,45 9 * * *", "2026-11-20T01:15:00+00:00", "2026-11-20T01:45:00+00:00"),
        ("0 9 31 2 1", "2026-01-01T00:00:00+00:00", "2026-02-02T01:00:00+00:00"),
        ("0 9 */1 * 1-5", "2026-11-20T01:00:00+00:00", "2026-11-23T01:00:00+00:00"),
        ("0 9 */2 * 1", "2026-11-23T01:00:00+00:00", "2026-12-07T01:00:00+00:00"),
        ("0 9 1 * */1", "2026-11-20T01:00:00+00:00", "2026-12-01T01:00:00+00:00"),
        ("0 9 */30 2 1", "2027-02-01T01:00:00+00:00", "2038-02-01T01:00:00+00:00"),
        ("0 9 29 2 */7", "2032-02-29T01:00:00+00:00", "2060-02-29T01:00:00+00:00"),
    ],
)
def test_cron_next_time(expression: str, after: str, expected: str) -> None:
    assert next_cron(expression, datetime.fromisoformat(after)).isoformat() == expected


@pytest.mark.parametrize(
    "expression",
    [
        "* * * *",
        "* * * * * *",
        "60 * * * *",
        "0 24 * * *",
        "0 0 0 * *",
        "0 0 * 13 *",
        "0 0 * * 8",
        "*/0 * * * *",
        "*/61 * * * *",
        "0 9 * * MON",
        "0 9 L * *",
        "0 9 * * 1#2",
        "0 0 30 2 *",
        "0 0 31 4 *",
        "0 9 * * 5-1",
        "0,,1 9 * * *",
        "0 0 ? * *",
        "０ 0 * * *",
        "* " * 100,
    ],
)
def test_invalid_cron_rejected(expression: str) -> None:
    with pytest.raises(ValueError):
        validate_cron(expression)


def test_normalization_naive_time_and_legacy_daily() -> None:
    assert validate_cron("0 9 */30 2 1") == "0 9 */30 2 1"
    assert validate_cron(" 0  9\t* * 1-5 ") == "0 9 * * 1-5"
    assert validate_cron("") == ""
    with pytest.raises(ValueError, match="时区"):
        next_cron("* * * * *", datetime(2026, 1, 1))
    after = datetime(2026, 11, 20, 1, 0, tzinfo=UTC)
    assert (
        next_schedule({"schedule_times": ["09:00", "15:30"]}, after)
        == next_time(["09:00", "15:30"], after)
        == datetime(2026, 11, 20, 7, 30, tzinfo=UTC)
    )
    assert next_time([], after) is None


def test_task_model_accepts_legacy_and_rejects_invalid_expression() -> None:
    values = dict(
        name="调度测试",
        device_id="00000000-0000-0000-0000-000000000001",
        python=r"C:\Python312\python.exe",
        queue_timeout_seconds=120,
    )
    task = TaskInput(**values)
    assert task.schedule_mode == "daily" and task.schedule_cron == ""
    with pytest.raises(ValueError):
        TaskInput(**values, schedule_cron="0 0 31 2 *")
