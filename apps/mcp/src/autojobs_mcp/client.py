"""工具与服务器鉴权桥的接口；此模块不持有管理员账号或执行 HTTP。"""

from typing import Any, Protocol


class AutoJobsError(Exception):
    """桥接层只能传入脱敏后的固定错误码与说明，不包含请求秘密。"""

    def __init__(self, code: str, message: str, status_code: int | None = None) -> None:
        self.code = code
        self.message = message
        self.status_code = status_code
        super().__init__(f"{code}: {message}")


class AutoJobsClient(Protocol):
    """实现方必须按本次令牌权限校验 method/path，禁止任意内部 API 转发。"""

    async def authorize(self, method: str, path: str) -> None:
        """昂贵输入处理前检查本次权限；request仍须在业务事务中重新校验。"""
        ...

    async def request(
        self, method: str, path: str, *, json: dict[str, Any] | None = None,
        params: dict[str, Any] | None = None, content: bytes | None = None,
        content_type: str | None = None,
    ) -> dict[str, Any]: ...
