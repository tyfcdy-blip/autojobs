"""从本地演示网页真实点击翻页、读取表格并导出 CSV。"""

from __future__ import annotations

import csv
from pathlib import Path
from typing import Any

from example_support import check_cancelled, output_directory, run_example


def scrape_table() -> dict[str, Any]:
    from browser_support import open_browser, visible_pause
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support.ui import WebDriverWait

    destination = output_directory()
    rows: list[tuple[str, str, int]] = []
    identifiers: set[str] = set()
    with open_browser() as browser:
        browser.get((Path(__file__).resolve().parent / "pages/table-1.html").as_uri())
        for page_number in (1, 2):
            check_cancelled()
            WebDriverWait(browser, 10).until(
                lambda current, expected=str(page_number): (
                    current.find_element(By.ID, "page-number").text == expected
                )
            )
            for row in browser.find_elements(By.CSS_SELECTOR, "#records tbody tr"):
                identifier, name, quantity_text = [cell.text for cell in row.find_elements(By.TAG_NAME, "td")]
                quantity = int(quantity_text)
                if identifier in identifiers or quantity < 0:
                    raise ValueError("网页表格包含重复编号或非法数量。")
                identifiers.add(identifier)
                rows.append((identifier, name, quantity))
            print(f"已读取第 {page_number} 页，累计 {len(rows)} 条记录。", flush=True)
            visible_pause()
            if page_number == 1:
                browser.find_element(By.ID, "next-page").click()
        browser_name = browser.capabilities["browserName"]
    if len(rows) != 6 or sum(row[2] for row in rows) != 55:
        raise ValueError("网页抓取结果与演示素材不符。")
    output = destination / "web-table.csv"
    with output.open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.writer(stream)
        writer.writerow(("编号", "名称", "数量"))
        writer.writerows(rows)
    return {"page_count": 2, "row_count": len(rows), "quantity_total": sum(row[2] for row in rows),
            "browser": browser_name, "output_path": str(output)}


if __name__ == "__main__":
    raise SystemExit(run_example("网页翻页抓取", scrape_table))
