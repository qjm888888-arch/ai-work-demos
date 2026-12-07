# -*- coding: utf-8 -*-
"""screenshot.py — Playwright 把 dashboard.html 截成 preview.png（可选产物）。

    python dashboard.py --src ..\\06-Excel清洗对账\\out --out out
    python screenshot.py --html out\\dashboard.html --out out\\preview.png

Playwright 未装或无浏览器时跳过并提示，不阻塞交付。
"""
import argparse
import pathlib
import sys


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--html", required=True, help="dashboard.html 路径")
    ap.add_argument("--out", default="out/preview.png", help="输出 png")
    ap.add_argument("--width", type=int, default=1440)
    args = ap.parse_args()

    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("SKIP: playwright 未安装，preview.png 省略")
        return 0

    html = pathlib.Path(args.html).resolve()
    out = pathlib.Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": args.width, "height": 900})
        page.goto(html.as_uri())
        page.wait_for_timeout(400)          # 等 SVG/字体落位
        page.screenshot(path=str(out), full_page=True)
        browser.close()
    print("preview.png → %s（%d bytes）" % (out, out.stat().st_size))
    return 0


if __name__ == "__main__":
    sys.exit(main())
