"""仅用于验证中台失败记录及钉钉通知，运行本包必然返回失败。"""

from script_sdk import write_result

if __name__ == "__main__":
    write_result(
        "failed", "局域网联调：这是主动触发的测试异常，脚本执行和结果回传正常。",
        {"expected_failure": True, "purpose": "验证失败记录与钉钉通知"},
        error={"code": "LAN_DEMO_EXPECTED_FAILURE", "type": "DemonstrationFailure"},
    )
    raise SystemExit(1)
