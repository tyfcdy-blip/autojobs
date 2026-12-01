"""本机规模边界：真实 PostgreSQL 聚合和分页，不把耗时作为生产容量承诺。"""

import json
import re
import uuid
from datetime import datetime, timedelta
from time import perf_counter
from typing import Any

from conftest import MACHINE, Clock, login
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import event

from autojobs.persistence.models import Device
from autojobs.services.auth import digest


def seed_devices(app: FastAPI, clock: Clock, start: int, end: int) -> list[tuple[datetime, str]]:
    expected_order: list[tuple[datetime, str]] = []
    with app.state.database.sessions() as db:
        for index in range(start, end):
            state = index % 10
            device_id = str(uuid.UUID(int=index + 1))
            created_at = clock() - timedelta(seconds=index // 4)
            active = None
            if state in {2, 3, 4, 8}:
                active = {
                    "run_id": f"scale-run-{index}",
                    "task_id": f"scale-task-{index}",
                    "state": "reconciling" if state == 4 else "running",
                }
            last_seen = clock()
            if state in {6, 9}:
                last_seen = None
            elif state == 7:
                last_seen = clock() - timedelta(seconds=60)
            db.add(
                Device(
                    id=device_id,
                    name=f"scale-device-{index:04d}",
                    token_hash=digest(f"synthetic-scale-token-{index}"),
                    created_at=created_at,
                    last_seen_at=last_seen,
                    revoked_at=clock() if state in {8, 9} else None,
                    worker_online=state != 5,
                    machine=MACHINE,
                    last_active_run=active,
                    last_sequence=0 if last_seen is None else 1,
                )
            )
            if state not in {8, 9}:
                expected_order.append((created_at, device_id))
        db.commit()
    return expected_order


def measured_get(
    client: TestClient, app: FastAPI, url: str
) -> tuple[dict[str, Any], dict[str, Any]]:
    statements: list[str] = []
    row_counts: list[int] = []

    def counted(
        connection: Any,
        cursor: Any,
        statement: str,
        parameters: Any,
        context: Any,
        executemany: bool,
    ) -> None:
        # 只记SQL结构与行数，不记录参数、账号、Cookie或设备令牌。
        statements.append(statement)
        row_counts.append(cursor.rowcount)

    engine = app.state.database.engine
    event.listen(engine, "after_cursor_execute", counted)
    started = perf_counter()
    try:
        response = client.get(url)
    finally:
        elapsed = (perf_counter() - started) * 1000
        event.remove(engine, "after_cursor_execute", counted)
    assert response.status_code == 200, response.text
    return response.json(), {
        "queries": len(statements),
        "rows": row_counts,
        "milliseconds": round(elapsed, 3),
        "statements": statements,
    }


def business_queries(measurement: dict[str, Any]) -> list[tuple[str, int]]:
    """分别约束两条必要鉴权与设备查询，不把安全重验变成总预算放宽。"""
    authentication: list[tuple[str, int]] = []
    business: list[tuple[str, int]] = []
    for statement, row_count in zip(measurement["statements"], measurement["rows"], strict=True):
        sql = " ".join(statement.lower().split())
        if re.search(r"\bfrom users join login_sessions\b", sql):
            assert "for share of users" in sql
            assert "users.is_active is true" in sql
            assert "login_sessions.revoked_at is null" in sql
            authentication.append(("user_lock", row_count))
        elif re.search(r"\bfrom login_sessions\b", sql):
            assert "login_sessions.user_id =" in sql
            assert "login_sessions.revoked_at is null" in sql
            assert "login_sessions.expires_at >" in sql
            authentication.append(("session_recheck", row_count))
        else:
            assert re.search(r"\bfrom devices\b", sql), "出现未归类的额外数据库查询"
            business.append((sql, row_count))
    assert authentication == [("user_lock", 1), ("session_recheck", 1)]
    # 会话必须在用户行锁取得之后重新读取；业务查询只能在完整鉴权之后执行。
    assert "for share of users" in measurement["statements"][0].lower()
    assert re.search(r"\bfrom login_sessions\b", measurement["statements"][1].lower())
    assert measurement["queries"] == 2 + len(business)
    return business


def assert_device_page_queries(measurement: dict[str, Any], rows: int) -> None:
    queries = business_queries(measurement)
    assert len(queries) == 2
    count_query, page_query = queries
    assert "count(devices.id)" in count_query[0] and count_query[1] == 1
    assert page_query[1] == rows
    assert "limit" in page_query[0] and "offset" in page_query[0]


def check_snapshot(
    client: TestClient, app: FastAPI, expected_order: list[tuple[datetime, str]], total_seeded: int
) -> dict[str, Any]:
    summary, overview_measurement = measured_get(client, app, "/api/overview")
    assert summary == {
        "devices_total": total_seeded * 8 // 10,
        "devices_online": total_seeded * 6 // 10,
        "devices_offline": total_seeded * 2 // 10,
        "devices_busy": total_seeded * 2 // 10,
        "devices_needs_attention": total_seeded * 4 // 10,
    }
    # 两条鉴权固定校验，业务仍仅一条聚合且只返回一行，不加载全部设备到Python。
    overview_queries = business_queries(overview_measurement)
    assert len(overview_queries) == 1
    assert "count(devices.id)" in overview_queries[0][0] and overview_queries[0][1] == 1
    expected_ids = [device_id for _, device_id in sorted(expected_order)]
    measurements: dict[str, Any] = {
        "seeded": total_seeded,
        "overview_queries": overview_measurement["queries"],
        "overview_auth_queries": 2,
        "overview_business_queries": len(overview_queries),
        "overview_ms": overview_measurement["milliseconds"],
    }
    for page_size in (20, 100):
        observed_ids: list[str] = []
        elapsed_pages: list[float] = []
        page_count = (len(expected_ids) + page_size - 1) // page_size
        for page in range(1, page_count + 2):
            url = f"/api/devices?page={page}&page_size={page_size}"
            body, measurement = measured_get(client, app, url)
            lower_bound = (page - 1) * page_size
            page_ids = [entry["id"] for entry in body["items"]]
            assert page_ids == expected_ids[lower_bound : lower_bound + page_size]
            assert body["total"] == len(expected_ids)
            assert body["page"] == page and body["page_size"] == page_size
            assert len(body["items"]) <= page_size
            assert not any("token_hash" in entry for entry in body["items"])
            # 业务仍固定count与分页两条，独立检查鉴权结构和分页返回行数。
            assert_device_page_queries(measurement, len(page_ids))
            observed_ids.extend(page_ids)
            elapsed_pages.append(measurement["milliseconds"])
        assert observed_ids == expected_ids
        assert len(set(observed_ids)) == len(expected_ids)
        repeated, repeat_measurement = measured_get(
            client, app, f"/api/devices?page=1&page_size={page_size}"
        )
        assert [entry["id"] for entry in repeated["items"]] == expected_ids[:page_size]
        assert_device_page_queries(repeat_measurement, len(expected_ids[:page_size]))
        elapsed_pages.append(repeat_measurement["milliseconds"])
        measurements[f"page_{page_size}"] = {
            "queries_each": repeat_measurement["queries"],
            "auth_queries_each": 2,
            "business_queries_each": 2,
            "requests": len(elapsed_pages),
            "first_ms": elapsed_pages[0],
            "max_ms": max(elapsed_pages),
            "total_ms": round(sum(elapsed_pages), 3),
        }
    return measurements


def test_1000_devices_keep_overview_and_pagination_bounded(
    client: TestClient, app: FastAPI, clock: Clock
) -> None:
    login(client)
    initial_order = seed_devices(app, clock, 0, 10)
    small = check_snapshot(client, app, initial_order, 10)
    all_order = initial_order + seed_devices(app, clock, 10, 1000)
    large = check_snapshot(client, app, all_order, 1000)
    assert small["overview_queries"] == large["overview_queries"]
    for page_size in (20, 100):
        key = f"page_{page_size}"
        assert small[key]["queries_each"] == large[key]["queries_each"]
    # -s展示实测值，保留时长证据；不设置依赖机器负载的脆弱性能阈值。
    print("DEVICE_SCALE_METRICS=" + json.dumps([small, large], sort_keys=True))
