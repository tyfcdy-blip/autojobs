"""通知操作仅经已鉴权桥转发，输入秘密不加入工具输出或日志。"""

from typing import Annotated, Any

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from pydantic import Field, SecretStr, StrictBool

from autojobs_mcp.client import AutoJobsClient
from autojobs_mcp.models import Identifier, Name, Page, PageSize
from autojobs_mcp.tools import CREATE, READ, UPDATE, request

Webhook = Annotated[SecretStr, Field(min_length=1, max_length=2048)]
OfflineDelay = Annotated[int, Field(strict=True, ge=60, le=86400)]
SigningSecret = Annotated[SecretStr, Field(min_length=1, max_length=256)]


def register(server: MCPServer, client: AutoJobsClient) -> None:
    @server.tool(annotations=READ)
    async def autojobs_list_notification_channels() -> dict[str, Any]:
        """列出钉钉机器人名称、启用与秘密配置状态，不返回 Webhook 或签名密钥。"""
        return await request(client, "GET", "notifications/channels")

    @server.tool(annotations=CREATE)
    async def autojobs_create_notification_channel(
        name: Name, webhook: Webhook, secret: SigningSecret | None = None,
        enabled: StrictBool = True, offline_delay_seconds: OfflineDelay | None = None,
    ) -> dict[str, Any]:
        """创建机器人；凭据只由受控配置客户端通过TLS传入，不写聊天和脚本。

        此操作只保存配置，不发送测试消息。
        """
        body: dict[str, Any] = {
            "name": name, "enabled": enabled,
            "webhook": webhook.get_secret_value(),
        }
        if offline_delay_seconds is not None:
            body["offline_delay_seconds"] = offline_delay_seconds
        if secret is not None:
            body["secret"] = secret.get_secret_value()
        return await request(client, "POST", "notifications/channels", json=body)

    @server.tool(annotations=UPDATE)
    async def autojobs_update_notification_channel(
        channel_id: Identifier, name: Name, enabled: StrictBool,
        webhook: Webhook | None = None,
        secret: SigningSecret | None = None, clear_secret: StrictBool = False,
        offline_delay_seconds: OfflineDelay | None = None,
    ) -> dict[str, Any]:
        """更新机器人；省略webhook/secret保留原值，clear_secret=true明确清除签名密钥。

        秘密只由受控配置客户端通过TLS传入，不要求用户把秘密贴进聊天。
        """
        if clear_secret and secret is not None:
            raise ToolError("SECRET_CONFLICT: 清除签名密钥与指定新密钥不能同时使用。")
        body: dict[str, Any] = {"name": name, "enabled": enabled}
        if offline_delay_seconds is not None:
            body["offline_delay_seconds"] = offline_delay_seconds
        if webhook is not None:
            body["webhook"] = webhook.get_secret_value()
        if secret is not None:
            body["secret"] = secret.get_secret_value()
        elif clear_secret:
            body["secret"] = ""
        return await request(client, "PUT", f"notifications/channels/{channel_id}", json=body)

    @server.tool(annotations=UPDATE)
    async def autojobs_delete_notification_channel(channel_id: Identifier) -> dict[str, Any]:
        """删除机器人配置并停止其待发送通知；保留历史记录。操作需明确授权。"""
        return await request(client, "DELETE", f"notifications/channels/{channel_id}")

    @server.tool(annotations=CREATE)
    async def autojobs_test_notification_channel(channel_id: Identifier) -> dict[str, Any]:
        """向指定钉钉群提交测试通知，需用户授权实际发送。

        返回 pending 不表示送达，继续查通知记录；超时不盲重发。
        """
        return await request(client, "POST", f"notifications/channels/{channel_id}/test", json={})

    @server.tool(annotations=READ)
    async def autojobs_list_notifications(
        page: Page = 1, page_size: PageSize = 20,
    ) -> dict[str, Any]:
        """查询通知投递记录；只有 sent 表示平台已收到机器人发送成功回执。"""
        return await request(
            client, "GET", "notifications", params={"page": page, "page_size": page_size}
        )
