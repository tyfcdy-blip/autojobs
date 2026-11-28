"""有界等待任务：用于排队、人工停止和运行超时验证。"""

import time

from script_sdk import cancellation_requested, write_result

for step in range(180):
    if cancellation_requested():
        print("收到停止请求，结束示例任务。", flush=True)
        break
    if step % 5 == 0:
        print(f"示例运行中：{step} 秒。", flush=True)
    time.sleep(1)
else:
    write_result("success", "有界等待结束", {"seconds": 180})
