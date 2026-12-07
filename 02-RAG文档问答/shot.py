# -*- coding: utf-8 -*-
import pathlib
from playwright.sync_api import sync_playwright
url = pathlib.Path("report.html").resolve().as_uri()
with sync_playwright() as pw:
    b = pw.chromium.connect_over_cdp("http://127.0.0.1:9222")
    pg = b.contexts[0].new_page()
    pg.set_viewport_size({"width":1200,"height":900})
    pg.goto(url, wait_until="load")
    pg.wait_for_timeout(800)
    pg.screenshot(path="report.png", full_page=True)
    print("saved report.png")
    pg.close()
