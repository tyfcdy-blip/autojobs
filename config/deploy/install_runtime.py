"""复用现有应用函数完成安装账号与就绪检查，不另建认证实现。"""

from __future__ import annotations

import getpass
import json
import time
import urllib.error
import urllib.request
import warnings

from install_support import InstallError, run

ACCOUNT_CODE = """
import json,sys
from sqlalchemy import select
from autojobs.settings import Settings
from autojobs.persistence.database import Database
from autojobs.persistence.models import User
from autojobs.services.auth import create_admin
from autojobs.main import utc_now
request=json.load(sys.stdin)
database=Database(Settings())
try:
    with database.sessions() as session:
        existing=session.scalar(select(User).where(User.username==request['username']))
        if existing is None and 'password' in request:
            create_admin(session,request['username'],request['password'],utc_now())
        print(json.dumps({'exists':existing is not None or 'password' in request}))
finally:
    database.close()
"""

ACTIVITY_CODE = """
import json
from sqlalchemy import select,func
from autojobs.settings import Settings
from autojobs.persistence.database import Database
from autojobs.persistence.operations import Run,Task
from autojobs.services.runs import TERMINAL
database=Database(Settings())
try:
    with database.sessions() as session:
        active=session.scalar(select(func.count()).select_from(Run).where(Run.state.not_in(TERMINAL)))
        scheduled=session.scalar(select(func.count()).select_from(Task).where(Task.configuration['schedule_enabled'].as_boolean().is_(True)))
        print(json.dumps({'active':active,'scheduled':scheduled}))
finally:
    database.close()
"""

READY_CODE = """
import urllib.request,urllib.error
try:
    urllib.request.urlopen('http://127.0.0.1:8000/api/auth/session',timeout=3)
except urllib.error.HTTPError as error:
    if error.code==401: raise SystemExit(0)
raise SystemExit(1)
"""


def create_accounts(compose: list) -> None:
    for username in ("admin_one", "admin_two"):
        command = [
            *compose,
            "run",
            "--rm",
            "-T",
            "autojobs-api",
            "python",
            "-c",
            ACCOUNT_CODE,
        ]
        existing = json.loads(
            run(command, input_text=json.dumps({"username": username}))
        )
        if existing["exists"]:
            print(f"{username} 已存在，保留原密码。", flush=True)
            continue
        with warnings.catch_warnings():
            warnings.simplefilter("error", getpass.GetPassWarning)
            password = getpass.getpass(f"{username} 密码（12–128字符）：")
            confirmation = getpass.getpass("再次输入密码：")
        if password != confirmation or not 12 <= len(password) <= 128:
            raise InstallError(
                "两次密码不一致或长度不在12–128字符之间；重跑install可继续。"
            )
        run(
            command, input_text=json.dumps({"username": username, "password": password})
        )
        print(f"{username} 已创建。", flush=True)


def wait_api(compose: list) -> None:
    for _ in range(20):
        try:
            run(
                [*compose, "exec", "-T", "autojobs-api", "python", "-c", READY_CODE],
                timeout=10,
            )
            return
        except InstallError:
            time.sleep(1)
    raise InstallError("API未在启动窗口内就绪；数据库与安装状态保留，可检查后重跑。")


def public_ready(url: str) -> None:
    # 使用系统可信证书，不提供跳过证书验证的生产开关。
    for suffix, expected in (("", 200), ("api/auth/session", 401)):
        try:
            with urllib.request.urlopen(url + suffix, timeout=15) as response:
                status = response.status
                final_url = response.url
        except urllib.error.HTTPError as error:
            status, final_url = error.code, error.url
        except (OSError, urllib.error.URLError) as exc:
            raise InstallError(
                "公网HTTPS访问失败；请检查证书、域名和Nginx，调度尚未启动。"
            ) from exc
        if status != expected or final_url != url + suffix:
            raise InstallError("公网网页或API状态不符合预期，调度尚未启动。")


def require_idle(compose: list) -> None:
    result = json.loads(
        run(
            [
                *compose,
                "run",
                "--rm",
                "-T",
                "autojobs-api",
                "python",
                "-c",
                ACTIVITY_CODE,
            ]
        )
    )
    if result["active"] or result["scheduled"]:
        raise InstallError(
            "仍有活动/排队运行或启用的定时。请先在网页暂停计划、处理运行后再回退。"
        )


def verify_database_identity(compose: list, installation_id: str) -> None:
    code = """
import json
from sqlalchemy import text
from autojobs.settings import Settings
from autojobs.persistence.database import Database
database=Database(Settings())
try:
    with database.engine.connect() as connection:
        result=connection.execute(text("SELECT current_database(), current_user, shobj_description(oid, 'pg_database') FROM pg_database WHERE datname=current_database()")).one()
        print(json.dumps(list(result)))
finally:
    database.close()
"""
    identity = json.loads(
        run([*compose, "run", "--rm", "-T", "autojobs-api", "python", "-c", code])
    )
    if identity != ["autojobs", "autojobs", "autojobs-install:" + installation_id]:
        raise InstallError("数据库连接身份或归属标记已变化，未启动或回退服务。")
