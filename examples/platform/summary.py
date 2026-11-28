"""隔离验收示例：读取包内 CSV 并返回汇总，不访问外部系统。"""

import csv
import sys
from pathlib import Path

from script_sdk import write_result

with Path("sample.csv").open(encoding="utf-8", newline="") as stream:
    records = list(csv.DictReader(stream))
total = sum(int(record["quantity"]) for record in records)
print(f"读取 {len(records)} 行，数量合计 {total}。", flush=True)
write_result("success", "示例表格处理完成", {
    "rows": len(records), "quantity": total, "python": sys.executable,
})
