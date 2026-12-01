"""显式迁移、交互创建管理员和启动服务；密码不接受命令行参数。"""

import argparse
import getpass
import sys
import warnings

import uvicorn
from pydantic import ValidationError
from sqlalchemy.exc import SQLAlchemyError

from autojobs.errors import ServiceError
from autojobs.main import create_app, utc_now
from autojobs.migration import upgrade
from autojobs.persistence.database import Database
from autojobs.services.auth import create_account
from autojobs.settings import Settings


def main() -> None:
    parser = argparse.ArgumentParser(description="AutoJobs 中台 M1A")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("migrate", help="将配置的 PostgreSQL 数据库升级到当前版本")
    control = commands.add_parser("control", help="启动定时、过期检查及通知控制进程")
    control.add_argument("--once", action="store_true")
    administrator = commands.add_parser("admin-create", help="交互创建管理员，无默认账号")
    administrator.add_argument("--username", required=True)
    account = commands.add_parser("account-create", help="交互创建管理员或普通成员")
    account.add_argument("--username", required=True)
    account.add_argument("--role", choices=("admin", "member"), default="member")
    serve = commands.add_parser("serve", help="启动 API")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    arguments = parser.parse_args()
    try:
        settings = Settings()  # type: ignore[call-arg]
        if arguments.command == "migrate":
            upgrade(settings)
            print("数据库迁移完成。")
        elif arguments.command in {"admin-create", "account-create"}:
            with warnings.catch_warnings():
                warnings.simplefilter("error", getpass.GetPassWarning)
                password = getpass.getpass("账号密码（12–128字符）：")
                confirmation = getpass.getpass("再次输入密码：")
            if password != confirmation:
                print("两次密码不一致，未创建账号。", file=sys.stderr)
                raise SystemExit(1)
            database = Database(settings)
            try:
                with database.sessions() as session:
                    create_account(session, arguments.username, password, utc_now(),
                                   role="admin" if arguments.command == "admin-create" else arguments.role)
                print("账号创建完成。")
            finally:
                database.close()
        elif arguments.command == "control":
            from autojobs.control import serve as control_serve

            control_serve(settings, once=arguments.once)
        else:
            uvicorn.run(
                create_app(settings),
                host=arguments.host,
                port=arguments.port,
                proxy_headers=False,
                access_log=False,
            )
    except ServiceError as error:
        print(error.message, file=sys.stderr)
        raise SystemExit(1) from None
    except (ValidationError, SQLAlchemyError):
        print("配置或数据库不可用，请检查环境配置及数据库状态。", file=sys.stderr)
        raise SystemExit(1) from None
    except (EOFError, getpass.GetPassWarning):
        print("需要支持密码隐藏输入的交互终端，未创建账号。", file=sys.stderr)
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
