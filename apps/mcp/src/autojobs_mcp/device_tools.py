"""查询当前授权范围内的状态，设备连接维护由平台管理员执行。"""

from typing import Any

from autojobs_protocol.models import plain_text
from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from autojobs_mcp.client import AutoJobsClient
from autojobs_mcp.models import Identifier, Name, Page, PageSize
from autojobs_mcp.tools import CREATE, READ, UPDATE, request


def register(server: MCPServer, client: AutoJobsClient) -> None:
    @server.tool(annotations=READ)
    async def autojobs_session() -> dict[str, Any]:
        """查询当前账号、令牌操作档位及数据范围；不输出 Cookie 或 CSRF 秘密。"""
        session = await request(client, "GET", "auth/session")
        return {
            key: session[key] for key in ("user", "access_profile", "data_scope", "expires_at")
            if key in session
        }

    @server.tool(annotations=READ)
    async def autojobs_overview() -> dict[str, Any]:
        """查询执行电脑在线/忙闲及任务、运行汇总。"""
        return {
            "devices": await request(client, "GET", "overview"),
            "tasks": await request(client, "GET", "task-overview"),
        }

    @server.tool(annotations=READ)
    async def autojobs_list_devices(page: Page = 1, page_size: PageSize = 20) -> dict[str, Any]:
        """分页查看已接入电脑；online 与 worker_online 都正常才可正常执行。"""
        return await request(client, "GET", "devices", params={"page": page, "page_size": page_size})

    @server.tool(annotations=READ)
    async def autojobs_get_device(device_id: Identifier) -> dict[str, Any]:
        """读取设备版本、在线状态、忙闲和当前运行。"""
        return await request(client, "GET", f"devices/{device_id}")

    @server.tool(annotations=CREATE)
    async def autojobs_create_pairing_code(name: Name) -> dict[str, Any]:
        """为新电脑创建一次性配对码；仅在用户要接入新设备时调用，勿重配现有电脑。

        返回 code 是短期秘密，只交给实际执行端，不写入脚本、日志或分享包。
        """
        try:
            name = plain_text(name.strip())
        except ValueError:
            raise ToolError("INVALID_NAME: 设备名不能为空或包含控制字符。") from None
        return await request(client, "POST", "devices/pairing-codes", json={"name": name})

    @server.tool(annotations=UPDATE)
    async def autojobs_revoke_device(device_id: Identifier) -> dict[str, Any]:
        """撤销指定电脑的连接，会影响后续运行；只在用户明确要求撤销时调用。

        不是离线故障修复或升级步骤，撤销后原身份不能恢复使用。
        """
        return await request(client, "POST", f"devices/{device_id}/revoke", json={})
