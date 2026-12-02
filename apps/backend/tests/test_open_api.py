"""真实PostgreSQL API幂等、来源、白名单及结果边界；设备执行由独立HTTPS链路覆盖。"""

from concurrent.futures import ThreadPoolExecutor
from uuid import uuid4

import pytest
from conftest import Clock
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from test_platform import setup_task

from autojobs.persistence.operations import Run


def token(client, task_id, **options):
    response = client.post("/api/api-tokens", json={
        "name": "外部合成系统", "allowed_task_ids": [task_id],
        "scopes": ["runs:read", "runs:execute"], "expires_in_days": 30,
        **options,
    })
    assert response.status_code == 201, response.text
    return response.json()


def call(client, task_id, secret, request_id=None, **extra):
    return client.post(f"/api/open/v1/tasks/{task_id}/runs", headers={"Authorization": "Bearer " + secret},
                       json={"request_id": request_id or str(uuid4()), **extra})


def test_submit_idempotent_result_and_source(client: TestClient, app: FastAPI):
    task, _ = setup_task(client)
    credential = token(client, task["id"])
    identifier = str(uuid4())
    response = call(client, task["id"], credential["token"], identifier)
    assert response.status_code == 202, response.text
    run = response.json()
    assert run["source"] == "api" and not run["finished"]
    assert run["status_url"] == "runs/" + run["run_id"]
    assert call(client, task["id"], credential["token"], identifier).json()["run_id"] == run["run_id"]
    headers = {"Authorization": "Bearer " + credential["token"]}
    result = client.get(f"/api/open/v1/runs/{run['run_id']}/result", headers=headers)
    assert result.status_code == 202 and result.json()["result"] is None
    with app.state.database.sessions() as db:
        record = db.get(Run, run["run_id"])
        record.state, record.message, record.error_code = "failed", "token=synthetic-secret", "BUSINESS_FAILED"
        record.result = {"status": "failed", "error": {"code": "BUSINESS_FAILED", "token": "synthetic"}}
        record.logs = "private logs do not return"
        db.commit()
    result = client.get(f"/api/open/v1/runs/{run['run_id']}/result", headers=headers)
    assert result.status_code == 200 and result.json()["finished"]
    assert result.json()["state"] == "failed" and result.json()["error_code"] == "BUSINESS_FAILED"
    assert "synthetic" not in result.text and "logs" not in result.json() and "parameters" not in result.json()
    listing = client.get("/api/runs?source=api").json()
    assert listing["total"] == 1 and listing["items"][0]["api_token_name"] == "外部合成系统"
    assert listing["items"][0]["requested_by_username"] == "admin_one"
    assert client.get("/api/runs?source=forged").status_code == 422


def test_token_namespace_allowlist_and_history_after_edit(client: TestClient, app: FastAPI):
    task, _ = setup_task(client)
    first = token(client, task["id"])
    second = token(client, task["id"])
    request_id = str(uuid4())
    run = call(client, task["id"], first["token"], request_id).json()
    other = call(client, task["id"], second["token"], request_id).json()
    assert run["run_id"] != other["run_id"]
    path = f"/api/open/v1/runs/{run['run_id']}"
    assert client.get(path, headers={"Authorization": "Bearer " + second["token"]}).status_code == 404
    updated = client.put(f"/api/api-tokens/{first['record']['id']}", json={
        "name": "已缩减权限", "scopes": ["runs:read", "runs:execute"],
        "allowed_task_ids": [], "expires_in_days": 30,
    })
    assert updated.status_code == 200, updated.text
    assert client.get(path, headers={"Authorization": "Bearer " + first["token"]}).status_code == 200
    assert call(client, task["id"], first["token"]).status_code == 403
    assert call(client, task["id"], first["token"], request_id).json()["run_id"] == run["run_id"]
    conflict = call(client, task["id"], first["token"], request_id, parameters=[])
    assert conflict.status_code == 409
    client.post(f"/api/api-tokens/{first['record']['id']}/revoke", json={})
    assert client.get(path, headers={"Authorization": "Bearer " + first["token"]}).status_code == 401


@pytest.mark.parametrize("authorization", [None, "Bearer bad", "Basic bad", "Bearer  bad", "Bearer bad extra"])
def test_auth_does_not_accept_browser_cookie(client: TestClient, authorization):
    task, _ = setup_task(client)
    headers = {"Authorization": authorization} if authorization else {}
    response = client.post(f"/api/open/v1/tasks/{task['id']}/runs", headers=headers,
                           json={"request_id": str(uuid4())})
    assert response.status_code == 401


def test_limits_and_business_refusal_persist_usage(client: TestClient, app: FastAPI):
    task, _ = setup_task(client)
    credential = token(client, task["id"])
    app.state.settings.api_rate_limit_per_minute = 2
    assert call(client, str(uuid4()), credential["token"]).status_code == 403
    assert call(client, str(uuid4()), credential["token"]).status_code == 403
    assert call(client, task["id"], credential["token"]).status_code == 429
    with app.state.database.sessions() as db:
        assert db.scalar(select(func.count(Run.id))) == 0
    app.state.settings.api_rate_limit_per_minute = 120
    app.state.settings.api_max_pending_runs = 1
    response = call(client, task["id"], credential["token"])
    assert response.status_code == 202
    assert call(client, task["id"], credential["token"]).status_code == 429


def test_concurrent_idempotency_and_readonly(client: TestClient, app: FastAPI):
    task, _ = setup_task(client)
    credential = token(client, task["id"])
    request_id = str(uuid4())
    with ThreadPoolExecutor(2) as pool:
        responses = list(pool.map(lambda _: call(client, task["id"], credential["token"], request_id), range(2)))
    assert all(r.status_code == 202 for r in responses)
    assert len({r.json()["run_id"] for r in responses}) == 1
    readonly = token(client, task["id"], scopes=["runs:read"])
    assert call(client, task["id"], readonly["token"]).status_code == 403


def test_expiry_and_reconciling_are_not_false_success(client: TestClient, app: FastAPI, clock: Clock):
    task, _ = setup_task(client)
    credential = token(client, task["id"], expires_in_days=1)
    created = call(client, task["id"], credential["token"]).json()
    with app.state.database.sessions() as db:
        db.get(Run, created["run_id"]).state = "reconciling"
        db.commit()
    path = f"/api/open/v1/runs/{created['run_id']}/result"
    headers = {"Authorization": "Bearer " + credential["token"]}
    result = client.get(path, headers=headers)
    assert result.status_code == 202 and result.json()["state"] == "reconciling"
    clock.advance(86401)
    assert client.get(path, headers=headers).status_code == 401


def test_boundary_and_token_purpose(client: TestClient, app: FastAPI):
    task, device_headers = setup_task(client)
    credential = token(client, task["id"])
    path = f"/api/open/v1/tasks/{task['id']}/runs"
    body = {"request_id": str(uuid4())}
    assert client.post(path, headers=device_headers, json=body).status_code == 401
    mcp = client.post("/api/mcp-tokens", json={"name": "MCP", "profile": "operator", "expires_in_days": 1}).json()
    assert call(client, task["id"], mcp["token"]).status_code == 401
    headers = {"Authorization": "Bearer " + credential["token"], "Origin": "https://forged.invalid"}
    assert client.post(path, headers=headers, json=body).status_code == 403
    duplicate = [("Authorization", "Bearer " + credential["token"]), ("Authorization", "Bearer " + credential["token"])]
    assert client.post(path, headers=duplicate, json=body).status_code == 401
    assert call(client, task["id"], credential["token"], source="manual").status_code == 422
    assert call(client, task["id"], credential["token"], parameters=[{"bad": "invalid"}]).status_code == 422
    response = client.post(path, headers={"Authorization": "Bearer " + credential["token"], "Content-Type": "application/json"}, content=b" " * 65537)
    assert response.status_code == 413
    # API令牌不得变成浏览器接口的会话凭据。
    client.cookies.clear()
    assert client.get("/api/tasks", headers={"Authorization": "Bearer " + credential["token"]}).status_code == 401


def test_manual_collision_is_not_returned_as_api_and_sources_are_distinct(client: TestClient):
    from uuid import UUID, uuid5

    from test_mcp_tokens import call as mcp_call
    from test_mcp_tokens import token as mcp_token
    from test_platform import submit
    task, _ = setup_task(client)
    credential = token(client, task["id"])
    external = str(uuid4())
    internal = str(uuid5(UUID(credential["record"]["id"]), external))
    manual = submit(client, task, request_id=internal)
    assert manual["source"] == "manual"
    assert call(client, task["id"], credential["token"], external).status_code == 409
    mcp = mcp_token(client)
    response = mcp_call(client, mcp["token"], "autojobs_run_task", {"task_id": task["id"], "request_id": str(uuid4())})
    assert response.status_code == 200, response.text
    assert response.json()["result"]["structuredContent"]["source"] == "mcp"
    assert client.get("/api/runs?source=mcp").json()["total"] == 1
    assert client.get("/api/runs?source=manual").json()["total"] == 1
    assert client.get("/api/runs?source=api").json()["total"] == 0
