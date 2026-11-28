"""可预期业务失败，用于验证失败返回值和通知记录。"""

from script_sdk import write_result

print("开始校验示例数据。", flush=True)
write_result(
    "failed", "示例数据缺少必填字段",
    {"completed_rows": 2, "failed_step": "字段校验"},
    error={"code": "DEMO_VALIDATION_FAILED", "details": "这是一条隔离验收记录。"},
)
raise SystemExit(1)
