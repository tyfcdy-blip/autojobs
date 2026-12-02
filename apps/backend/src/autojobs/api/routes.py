"""同步路由与同步数据库会话；应用工厂负责注入配置和时钟。"""

from collections.abc import Iterator
from datetime import datetime
from typing import Annotated, Any

from autojobs_protocol.models import (
    DeviceId,
    DeviceIdentity,
    Heartbeat,
    HeartbeatReceipt,
    RegisterRequest,
    RegisterResponse,
)
from fastapi import APIRouter, Depends, Query, Request, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from autojobs.api.models import EmptyRequest, LoginRequest, PairingRequest
from autojobs.persistence.models import Device, User
from autojobs.services import auth, devices, mcp_tokens
from autojobs.services.access import Actor, as_actor, require_platform
from autojobs.settings import Settings

router = APIRouter(prefix="/api")


def database(request: Request) -> Iterator[Session]:
    with request.app.state.database.sessions() as session:
        yield session


DatabaseSession = Annotated[Session, Depends(database)]


def settings(request: Request) -> Settings:
    return request.app.state.settings


def instant(request: Request) -> datetime:
    return request.app.state.clock()


def admin(request: Request, db: DatabaseSession) -> Actor:
    principal = request.scope.get(mcp_tokens.SCOPE_KEY)
    if type(principal) is mcp_tokens.McpPrincipal:
        required = mcp_tokens.required_scope(request.method, request.url.path.removeprefix("/api"))
        record, user = mcp_tokens.authenticate(db, principal, instant(request), required)
        return Actor(user, mcp_tokens.data_scope(record), record.id, source="mcp")
    # 账号变更在独占管理锁内重验会话，避免两个管理员互改时共享行锁升级死锁。
    management_write = request.url.path.startswith("/api/accounts") and request.method != "GET"
    return as_actor(auth.authenticate(db, request.cookies.get(auth.COOKIE_NAME), instant(request),
                                     lock=not management_write))


Admin = Annotated[Actor, Depends(admin)]


def write_admin(request: Request, user: Admin) -> Actor:
    if type(request.scope.get(mcp_tokens.SCOPE_KEY)) is mcp_tokens.McpPrincipal:
        return user
    auth.require_csrf(request.cookies[auth.COOKIE_NAME], request.headers.get("X-CSRF-Token"))
    return user


WriteAdmin = Annotated[Actor, Depends(write_admin)]


def platform_admin(user: Admin) -> Actor:
    require_platform(user)
    return user


def write_platform_admin(user: WriteAdmin) -> Actor:
    require_platform(user)
    return user


PlatformAdmin = Annotated[Actor, Depends(platform_admin)]
WritePlatformAdmin = Annotated[Actor, Depends(write_platform_admin)]


def session_response(user: User | Actor, token: str) -> dict[str, Any]:
    return {
        "user": {"id": user.id, "username": user.username, "role": user.role},
        "csrf_token": auth.csrf_for(token),
    }


@router.post("/auth/login")
def login(
    body: LoginRequest, request: Request, response: Response, db: DatabaseSession
) -> dict[str, Any]:
    config = settings(request)
    user, token = auth.login(
        db,
        config,
        instant(request),
        username=body.username,
        password=body.password,
        client_key=request.client.host if request.client else "unknown",
        old_token=request.cookies.get(auth.COOKIE_NAME),
    )
    response.set_cookie(
        auth.COOKIE_NAME,
        token,
        max_age=config.session_seconds,
        secure=config.secure_cookies,
        httponly=True,
        samesite="lax",
        path="/",
    )
    return session_response(user, token)


@router.get("/auth/session")
def current_session(request: Request, user: Admin) -> dict[str, Any]:
    return session_response(user, request.cookies[auth.COOKIE_NAME])


@router.post("/auth/logout", status_code=204)
def logout(body: EmptyRequest, request: Request, db: DatabaseSession, user: WriteAdmin) -> Response:
    auth.logout(db, user.user, request.cookies[auth.COOKIE_NAME], instant(request))
    response = Response(status_code=204)
    response.delete_cookie(
        auth.COOKIE_NAME,
        path="/",
        secure=settings(request).secure_cookies,
        httponly=True,
        samesite="lax",
    )
    return response


@router.get("/overview")
def overview(request: Request, db: DatabaseSession, user: Admin) -> dict[str, int]:
    return devices.overview(db, settings(request), instant(request))


@router.post("/devices/pairing-codes", status_code=201)
def pairing_code(
    body: PairingRequest, request: Request, db: DatabaseSession, user: WritePlatformAdmin
) -> dict[str, Any]:
    return devices.pairing_code(db, user, body.name, settings(request), instant(request))


@router.get("/devices")
def list_devices(
    request: Request,
    db: DatabaseSession,
    user: Admin,
    page: Annotated[int, Query(ge=1, le=2147483647)] = 1,
    page_size: Annotated[int, Query(ge=1, le=100)] = 20,
) -> dict[str, Any]:
    config, now = settings(request), instant(request)
    total = db.scalar(select(func.count(Device.id)).where(Device.revoked_at.is_(None)))
    records = db.scalars(
        select(Device)
        .where(Device.revoked_at.is_(None))
        .order_by(Device.created_at, Device.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return {
        "items": devices.summaries_for_actor(db, list(records), config, now, user),
        "total": total,
        "page": page,
        "page_size": page_size,
        "heartbeat_interval_seconds": config.heartbeat_interval_seconds,
        "offline_after_seconds": config.offline_after_seconds,
    }


@router.get("/devices/{device_id}")
def device_detail(
    device_id: DeviceId, request: Request, db: DatabaseSession, user: Admin
) -> dict[str, Any]:
    return devices.summary_for_actor(db, devices.get_device(db, device_id), settings(request),
                                     instant(request), user)


@router.post("/devices/{device_id}/revoke")
def revoke(
    device_id: DeviceId, body: EmptyRequest, request: Request, db: DatabaseSession, user: WritePlatformAdmin
) -> dict[str, Any]:
    now = instant(request)
    return devices.summary(devices.revoke(db, device_id, user, now), settings(request), now)


@router.post("/agent/register", status_code=201, response_model=RegisterResponse)
def register(body: RegisterRequest, request: Request, db: DatabaseSession) -> dict[str, Any]:
    return devices.register(db, body, settings(request), instant(request))


@router.get("/agent/self", response_model=DeviceIdentity)
def device_self(request: Request, db: DatabaseSession) -> dict[str, Any]:
    device = devices.authenticate_device(db, request.headers.get("Authorization"))
    config = settings(request)
    return {
        "device_id": device.id,
        "device_name": device.name,
        "last_sequence": device.last_sequence,
        "heartbeat_interval_seconds": config.heartbeat_interval_seconds,
        "offline_after_seconds": config.offline_after_seconds,
    }


@router.post("/agent/heartbeat", response_model=HeartbeatReceipt)
def heartbeat(body: Heartbeat, request: Request, db: DatabaseSession) -> dict[str, Any]:
    return devices.heartbeat(
        db, request.headers.get("Authorization"), body, settings(request), instant(request)
    )
