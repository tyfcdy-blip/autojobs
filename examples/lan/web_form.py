"""真实填写本地演示表单并读取浏览器计算结果。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from example_support import output_directory, run_example


def fill_form() -> dict[str, Any]:
    from browser_support import open_browser, visible_pause
    from selenium.webdriver.common.by import By
    from selenium.webdriver.support.ui import WebDriverWait

    destination = output_directory()
    with open_browser() as browser:
        browser.get((Path(__file__).resolve().parent / "pages/form.html").as_uri())
        visible_pause()
        for field, value in (("left", "17"), ("right", "25")):
            control = browser.find_element(By.ID, field)
            control.clear()
            control.send_keys(value)
        visible_pause()
        browser.find_element(By.ID, "calculate").click()
        WebDriverWait(browser, 10).until(
            lambda current: current.find_element(By.ID, "answer").get_attribute("data-ready") == "1"
        )
        answer = int(browser.find_element(By.ID, "answer").text)
        if answer != 17 + 25:
            raise ValueError(f"页面计算结果不符：{answer}。")
        print(f"已填写表单并点击计算，页面返回：17 + 25 = {answer}。", flush=True)
        screenshot = destination / "form.png"
        if not browser.save_screenshot(str(screenshot)):
            raise OSError("浏览器截图未能保存。")
        visible_pause()
        result = {"left": 17, "right": 25, "answer": answer,
                  "browser": browser.capabilities["browserName"],
                  "screenshot": str(screenshot), "output_path": str(destination / "form.json")}
        Path(result["output_path"]).write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8",
        )
        return result


if __name__ == "__main__":
    raise SystemExit(run_example("网页填表计算", fill_form))
