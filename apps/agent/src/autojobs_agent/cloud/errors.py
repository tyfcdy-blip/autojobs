"""对外只暴露固定错误，不回显凭据、响应原文或请求头。"""


class CloudError(RuntimeError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
