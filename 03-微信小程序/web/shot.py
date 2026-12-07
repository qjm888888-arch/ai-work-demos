# -*- coding: utf-8 -*-
"""shot.py — 打开 H5 演示页，真实下一单后截图 preview.png

前置：后端已在 127.0.0.1:8765 运行（python server/app.py）。
浏览器走本机 CDP 9222 连接（与管理 Edge 同一实例）。
"""
import pathlib
import subprocess
import sys
import time
import urllib.request

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent.parent
URL = "http://127.0.0.1:8765/"

# 直连本机后端，不吃代理
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def wait_server(timeout=30):
    for _ in range(timeout * 2):
        try:
            OPENER.open(URL + "api/services", timeout=2)
            return True
        except Exception:
            time.sleep(0.5)
    return False


def main():
    if not wait_server():
        print("后端未启动，请先运行: python server/app.py")
        sys.exit(1)

    with sync_playwright() as pw:
        browser = pw.chromium.connect_over_cdp("http://127.0.0.1:9222")
        ctx = browser.contexts[0] if browser.contexts else browser.new_context()
        pg = ctx.new_page()
        pg.set_viewport_size({"width": 480, "height": 900})
        pg.goto(URL, wait_until="load")
        pg.wait_for_selector(".svc", timeout=10000)

        # 1) 点第一个服务的「预约这个服务」
        pg.click(".svc:first-child .btn-primary")
        pg.wait_for_selector("#slots .slot:not(.disabled)", timeout=10000)

        # 2) 选日期 + 第一个可约时段
        pg.evaluate("document.getElementById('date').value = '2026-12-20'")
        pg.evaluate("document.getElementById('date').dispatchEvent(new Event('change'))")
        pg.wait_for_function(
            "document.querySelectorAll('#slots .slot:not(.disabled)').length > 0",
            timeout=10000)
        pg.click("#slots .slot:not(.disabled)")

        # 3) 填手机号和姓名，提交
        pg.fill("#phone", "13812345678")
        pg.fill("#name", "演示用户")
        pg.click("#submitBtn")

        # 4) 等下单成功提示出现
        pg.wait_for_selector(".msg-ok", timeout=10000)
        pg.wait_for_timeout(600)  # 让「我的预约」卡片渲染完

        out = ROOT / "web" / "preview.png"
        pg.screenshot(path=str(out), full_page=True)
        print("saved", out)

        # 把下单结果打到控制台备查
        print(pg.inner_text(".msg-ok"))
        pg.close()


if __name__ == "__main__":
    main()
