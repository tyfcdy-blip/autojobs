"""每日与五段 Cron 的单一调度实现；上海时区，按天跳转限制计算规模。"""

import re
from calendar import monthrange
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta, timezone
from functools import lru_cache
from typing import Any

SHANGHAI = timezone(timedelta(hours=8))
CRON_ERROR = "Cron 需要五段：分 时 日 月 周；支持数字、*、逗号、区间和步长。"


@dataclass(frozen=True)
class Cron:
    minutes: tuple[int, ...]
    hours: tuple[int, ...]
    days: tuple[int, ...]
    months: tuple[int, ...]
    weekdays: tuple[int, ...]
    any_day: bool
    any_weekday: bool


def _field(value: str, low: int, high: int) -> tuple[int, ...]:
    selected: set[int] = set()
    for segment in value.split(","):
        match = re.fullmatch(r"(\*|[0-9]{1,2}(?:-[0-9]{1,2})?)(?:/([0-9]{1,2}))?", segment)
        if match is None:
            raise ValueError(CRON_ERROR)
        base, step_text = match.groups()
        step = int(step_text) if step_text else 1
        if not 1 <= step <= high - low + 1:
            raise ValueError("Cron 步长超出该字段范围。")
        if base == "*":
            start, end = low, high
        elif "-" in base:
            start, end = map(int, base.split("-"))
        else:
            start = int(base)
            end = high if step_text else start
        if not low <= start <= end <= high:
            raise ValueError("Cron 数值或区间超出字段范围。")
        selected.update(range(start, end + 1, step))
    return tuple(sorted(selected))


@lru_cache(maxsize=256)
def parse_cron(expression: str) -> Cron:
    if len(expression) > 160:
        raise ValueError("Cron 最多 160 字符。")
    fields = expression.split()
    if len(fields) != 5:
        raise ValueError(CRON_ERROR)
    minutes, hours, days, months, weekdays = (
        _field(value, low, high)
        for value, (low, high) in zip(
            fields, ((0, 59), (0, 23), (1, 31), (1, 12), (0, 7)), strict=True
        )
    )
    return Cron(
        minutes,
        hours,
        days,
        months,
        tuple(sorted({day % 7 for day in weekdays})),
        # 与常见 cronie 一致：星号开头（包括 */n）保留日/周交集语义。
        fields[2].startswith("*"),
        fields[4].startswith("*"),
    )


def next_cron(expression: str, after: datetime) -> datetime:
    if after.tzinfo is None or after.utcoffset() is None:
        raise ValueError("调度时间必须包含时区。")
    cron = parse_cron(expression)
    local = after.astimezone(SHANGHAI)
    # 公历400年有146097天（整周），覆盖日期/星期的完整周期。
    # 只访问声明月份及候选日，不能因闰日与星期的长间隔误判无计划。
    intersection = cron.any_day or cron.any_weekday
    for year in range(local.year, min(local.year + 400, 9999) + 1):
        for month in cron.months:
            if year == local.year and month < local.month:
                continue
            last_day = monthrange(year, month)[1]
            days = cron.days if intersection else range(1, last_day + 1)
            for number in days:
                if number > last_day:
                    continue
                day = datetime(year, month, number, tzinfo=SHANGHAI)
                if day.date() < local.date():
                    continue
                day_matches = number in cron.days
                week_matches = (day.weekday() + 1) % 7 in cron.weekdays
                if not (
                    day_matches and week_matches if intersection else day_matches or week_matches
                ):
                    continue
                for hour in cron.hours:
                    for minute in cron.minutes:
                        candidate = day.replace(hour=hour, minute=minute)
                        if candidate > local:
                            return candidate.astimezone(UTC)
    raise ValueError("Cron 在完整公历周期或支持的日期范围内没有可执行日期，请检查组合。")


def validate_cron(expression: str) -> str:
    normalized = " ".join(expression.split())
    if normalized:
        next_cron(normalized, datetime(2000, 1, 1, tzinfo=UTC))
    return normalized


def next_time(times: list[str], after: datetime) -> datetime | None:
    if not times:
        return None
    if after.tzinfo is None or after.utcoffset() is None:
        raise ValueError("调度时间必须包含时区。")
    local = after.astimezone(SHANGHAI)
    for offset in (0, 1):
        day = local + timedelta(days=offset)
        for value in sorted(times):
            hour, minute = map(int, value.split(":"))
            candidate = day.replace(hour=hour, minute=minute, second=0, microsecond=0)
            if candidate > local:
                return candidate.astimezone(UTC)
    raise ValueError("每日时间无法计算")


def next_schedule(configuration: dict[str, Any], after: datetime) -> datetime | None:
    if configuration.get("schedule_mode", "daily") == "cron":
        return next_cron(configuration["schedule_cron"], after)
    return next_time(configuration.get("schedule_times", []), after)


def validate_schedule(configuration: dict[str, Any]) -> None:
    if configuration.get("schedule_mode", "daily") == "cron":
        if not configuration.get("schedule_cron") or configuration.get("schedule_times"):
            raise ValueError("Cron 模式需填写表达式，且不能同时设置每日时间。")
    elif configuration.get("schedule_cron"):
        raise ValueError("每日模式不能同时设置 Cron 表达式。")
    elif configuration.get("schedule_enabled") and not configuration.get("schedule_times"):
        raise ValueError("启用定时前需要设置至少一个时间。")
