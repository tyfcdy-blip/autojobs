"""只启动本次拥有的浏览器和临时配置，不连接用户现有登录会话。"""

from __future__ import annotations

import os
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

from example_support import check_cancelled
from selenium import webdriver
from selenium.webdriver.remote.webdriver import WebDriver


def installed_browser() -> tuple[str, Path]:
    preference = os.environ.get("AUTOJOBS_DEMO_BROWSER", "auto").lower()
    if preference not in {"auto", "edge", "chrome"}:
        raise ValueError("AUTOJOBS_DEMO_BROWSER 只能为 auto、edge 或 chrome。")
    browsers = ("edge", "chrome") if preference == "auto" else (preference,)
    locations = [os.environ.get(key) for key in ("ProgramFiles(x86)", "ProgramFiles", "LOCALAPPDATA")]
    for browser in browsers:
        relative = "Microsoft/Edge/Application/msedge.exe" if browser == "edge" else (
            "Google/Chrome/Application/chrome.exe"
        )
        for location in locations:
            if location and (candidate := Path(location) / relative).is_file():
                return browser, candidate
    raise RuntimeError("未找到已安装的 Edge 或 Chrome，请先在执行电脑安装浏览器。")


def visible_pause() -> None:
    check_cancelled()
    if os.environ.get("AUTOJOBS_DEMO_HEADLESS") != "1":
        time.sleep(2)


@contextmanager
def open_browser() -> Iterator[WebDriver]:
    browser, binary = installed_browser()
    # 只允许获取驱动，不隐式安装或升级用户浏览器；网络等待有界。
    os.environ["SE_TIMEOUT"] = "45"
    os.environ["SE_AVOID_BROWSER_DOWNLOAD"] = "true"
    os.environ["SE_AVOID_STATS"] = "true"
    with TemporaryDirectory(prefix="autojobs-lan-browser-") as profile:
        options = webdriver.EdgeOptions() if browser == "edge" else webdriver.ChromeOptions()
        options.binary_location = str(binary)
        for argument in (
            f"--user-data-dir={profile}", "--no-first-run", "--no-default-browser-check",
            "--disable-extensions", "--disable-background-networking", "--window-size=1120,820",
        ):
            options.add_argument(argument)
        if os.environ.get("AUTOJOBS_DEMO_HEADLESS") == "1":
            options.add_argument("--headless=new")
        driver = None
        try:
            driver = webdriver.Edge(options=options) if browser == "edge" else (
                webdriver.Chrome(options=options)
            )
            driver.set_page_load_timeout(20)
            driver.set_script_timeout(10)
            yield driver
        finally:
            if driver is not None:
                driver.quit()
