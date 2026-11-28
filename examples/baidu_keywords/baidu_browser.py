"""用本轮浏览器执行普通百度搜索；验证当前查询后保存整页 PNG。"""

from __future__ import annotations

import base64
import math
import time
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from script_sdk import cancellation_requested
from selenium.common.exceptions import StaleElementReferenceException, TimeoutException
from selenium.webdriver.common.by import By
from selenium.webdriver.remote.webdriver import WebDriver
from selenium.webdriver.remote.webelement import WebElement
from selenium.webdriver.support.ui import WebDriverWait

HOME = "https://www.baidu.com/"


class SearchError(RuntimeError):
    """可以直接展示的搜索失败原因。"""


def check_cancelled() -> None:
    if cancellation_requested():
        raise SearchError("已收到停止请求，停止后续关键词。")


def pause(seconds: float) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        check_cancelled()
        time.sleep(min(0.2, max(0, deadline - time.monotonic())))


def check_page(browser: WebDriver) -> None:
    check_cancelled()
    # 正常查询词也可能含“百度安全验证”，不能把“关键词_百度搜索”误认作验证页。
    if browser.title.strip() in {"百度安全验证", "百度安全检查"}:
        raise SearchError("百度要求安全验证；本轮停止，请人工处理后再决定重跑。")
    address = urlsplit(browser.current_url)
    expected = urlsplit(HOME)
    hosts = {expected.hostname}
    if expected.hostname == "www.baidu.com":
        hosts.add("baidu.com")
    if (
        address.scheme != expected.scheme
        or address.hostname not in hosts
        or address.port != expected.port
    ):
        raise SearchError("页面离开百度普通搜索入口，可能需要安全验证；本轮停止，请人工检查。")


def visible_element(browser: WebDriver, selectors: tuple[str, ...]) -> WebElement | bool:
    check_page(browser)
    for selector in selectors:
        for element in browser.find_elements(By.CSS_SELECTOR, selector):
            if element.is_displayed() and element.is_enabled():
                return element
    return False


def current_results_ready(browser: WebDriver, keyword: str) -> bool:
    check_page(browser)
    address = urlsplit(browser.current_url)
    if address.path != "/s" or parse_qs(address.query).get("wd") != [keyword]:
        return False
    containers = browser.find_elements(By.CSS_SELECTOR, "#content_left")
    if not containers or not containers[0].is_displayed():
        return False
    # 查询URL与可见结果同时成立，避免把上一轮、加载骨架或验证页保存为成功。
    titles = containers[0].find_elements(By.CSS_SELECTOR, "h3")
    return any(title.is_displayed() and title.text.strip() for title in titles) or any(
        phrase in containers[0].text for phrase in ("没有找到与", "未找到相关结果")
    )


def capture_full_page(browser: WebDriver, destination: Path) -> tuple[int, int]:
    check_cancelled()
    dimensions = browser.execute_cdp_cmd("Page.getLayoutMetrics", {})["cssContentSize"]
    width, height = (math.ceil(dimensions[axis]) for axis in ("width", "height"))
    if not (0 < width <= 5000 and 0 < height <= 20000 and width * height <= 30_000_000):
        raise SearchError("网页尺寸超过整页截图上限，未生成不完整的截图。")
    response = browser.execute_cdp_cmd(
        "Page.captureScreenshot",
        {
            "format": "png",
            "fromSurface": True,
            "captureBeyondViewport": True,
            "clip": {"x": 0, "y": 0, "width": width, "height": height, "scale": 1},
        },
    )
    encoded = response.get("data", "")
    if not isinstance(encoded, str) or len(encoded) > 64 * 1024 * 1024:
        raise SearchError("截图内容无效或超过大小上限。")
    image = base64.b64decode(encoded, validate=True)
    if not image.startswith(b"\x89PNG\r\n\x1a\n"):
        raise SearchError("浏览器没有返回有效的 PNG 截图。")
    # 独占新文件；不覆盖上轮结果或用户文件，写入失败保留现场供诊断。
    with destination.open("xb") as target:
        target.write(image)
    return width, height


def search_and_capture(
    browser: WebDriver,
    keyword: str,
    destination: Path,
    timeout_seconds: int,
) -> dict[str, str | int]:
    browser.set_page_load_timeout(timeout_seconds)
    browser.set_script_timeout(min(timeout_seconds, 15))
    try:
        check_cancelled()
        browser.get(HOME)
        waiting = WebDriverWait(
            browser,
            timeout_seconds,
            poll_frequency=0.25,
            ignored_exceptions=(StaleElementReferenceException,),
        )
        field = waiting.until(
            lambda current: visible_element(
                current, ("#chat-textarea", "#kw", "textarea[name='wd']")
            )
        )
        field.clear()
        field.send_keys(keyword)
        button = waiting.until(
            lambda current: visible_element(current, ("#chat-submit-button", "#su"))
        )
        button.click()
        waiting.until(lambda current: current_results_ready(current, keyword))
        # 页面已具备当前查询结果；给图片/字体有限加载时间，不无限等待动态广告网络。
        pause(1)
        if not current_results_ready(browser, keyword):
            raise SearchError("截图前页面状态发生变化，未将当前页面记为成功。")
        width, height = capture_full_page(browser, destination)
        return {
            "url": browser.current_url,
            "title": browser.title,
            "screenshot": str(destination),
            "width": width,
            "height": height,
        }
    except TimeoutException as exc:
        raise SearchError("百度页面加载或搜索结果等待超时，请检查网络或是否出现安全验证。") from exc
