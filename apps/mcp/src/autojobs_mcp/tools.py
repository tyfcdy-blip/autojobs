"""工具共有的安全错误转换和 MCP 风险声明。"""

from typing import Any

from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from autojobs_mcp.client import AutoJobsClient, AutoJobsError

READ = ToolAnnotations(
    read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=True
)
CREATE = ToolAnnotations(
    read_only_hint=False, destructive_hint=False, idempotent_hint=False, open_world_hint=True
)
REPLACE = ToolAnnotations(
    read_only_hint=False, destructive_hint=True, idempotent_hint=False, open_world_hint=True
)
UPDATE = ToolAnnotations(
    read_only_hint=False, destructive_hint=True, idempotent_hint=True, open_world_hint=True
)
EXECUTE = ToolAnnotations(
    read_only_hint=False, destructive_hint=True, idempotent_hint=True, open_world_hint=True
)
CHECK = ToolAnnotations(
    read_only_hint=False, destructive_hint=False, idempotent_hint=True, open_world_hint=True
)


async def request(
    client: AutoJobsClient, method: str, path: str, *,
    json: dict[str, Any] | None = None, params: dict[str, Any] | None = None,
    content: bytes | None = None, content_type: str | None = None,
) -> dict[str, Any]:
    try:
        return await client.request(
            method, path, json=json, params=params, content=content, content_type=content_type
        )
    except AutoJobsError as error:
        # 只透出客户端已脱敏的错误，SDK 将 ToolError 标记为 isError。
        raise ToolError(f"{error.code}: {error.message}") from None
