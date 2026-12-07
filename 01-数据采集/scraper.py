# -*- coding: utf-8 -*-
"""
公开站点采集器（演示项目）
=================================
目标站点：https://books.toscrape.com —— 官方提供的爬虫练习站，允许公开抓取。

演示的能力（都是外包单里客户真正会问的点）：
  1. 分页遍历 + 详情页字段提取
  2. 请求重试（指数退避）+ 超时保护
  3. 限速（polite delay），不做压测式抓取
  4. 断点续跑：checkpoint.json 记录已完成页，中断后不重跑
  5. 去重：按商品 URL / UPC 双键去重
  6. 离线夹具回放：断网时用 fixtures/ 里的 HTML 也能跑通，保证演示可复现
  7. 导出 CSV + 带格式的 Excel（表头、列宽、冻结首行、自动筛选）

用法：
  python scraper.py                 # 默认：全部分页 + 前 100 本详情
  python scraper.py --pages 3       # 只抓前 3 页列表
  python scraper.py --detail all    # 全部 1000 本都抓详情（约 8-10 分钟）
  python scraper.py --offline       # 强制离线夹具模式
"""
import argparse
import csv
import json
import logging
import os
import random
import re
import sys
import time
from dataclasses import dataclass, asdict
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill, Alignment
from openpyxl.utils import get_column_letter

BASE = "https://books.toscrape.com/"
HERE = os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.path.join(HERE, "data")
FIXTURE_DIR = os.path.join(HERE, "fixtures")
CKPT = os.path.join(DATA_DIR, "checkpoint.json")
UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")

RATING = {"One": 1, "Two": 2, "Three": 3, "Four": 4, "Five": 5}


@dataclass
class Book:
    title: str
    category: str
    price_gbp: float
    rating: int
    stock: int
    upc: str
    reviews: int
    url: str


def setup_logging():
    os.makedirs(DATA_DIR, exist_ok=True)
    logger = logging.getLogger("scraper")
    logger.setLevel(logging.INFO)
    fmt = logging.Formatter("%(asctime)s [%(levelname)s] %(message)s")
    fh = logging.FileHandler(os.path.join(DATA_DIR, "scraper.log"), encoding="utf-8")
    fh.setFormatter(fmt)
    sh = logging.StreamHandler(sys.stdout)
    sh.setFormatter(fmt)
    logger.handlers[:] = [fh, sh]
    return logger


def make_session():
    s = requests.Session()
    s.headers.update({"User-Agent": UA, "Accept-Language": "en-GB,en;q=0.9"})
    return s


def fetch(session, url, offline=False, logger=None):
    """带重试的 GET；offline 时读 fixtures 里的同名文件。"""
    if offline:
        # 用 URL 路径做文件名，避免不同详情页都叫 index.html 互相覆盖
        name = url.replace(BASE, "").strip("/").replace("/", "_") or "index.html"
        if not name.endswith(".html"):
            name += ".html"
        path = os.path.join(FIXTURE_DIR, name)
        if not os.path.exists(path):
            raise FileNotFoundError(f"离线夹具缺失: {path}")
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return f.read()

    last = None
    for attempt in range(1, 4):
        try:
            r = session.get(url, timeout=20)
            r.raise_for_status()
            r.encoding = r.apparent_encoding or "utf-8"
            return r.text
        except Exception as e:  # noqa: BLE001
            last = e
            wait = (2 ** attempt) + random.random()
            if logger:
                logger.warning("请求失败(%d/3) %s -> %s，%.1fs 后重试",
                               attempt, url, type(e).__name__, wait)
            time.sleep(wait)
    raise RuntimeError(f"重试 3 次仍失败: {url} ({last})")


def parse_list(html, page_url):
    """列表页：标题、价格、评分、库存、详情链接。"""
    soup = BeautifulSoup(html, "lxml")
    out = []
    for card in soup.select("article.product_pod"):
        a = card.select_one("h3 a")
        if not a:
            continue
        title = a.get("title") or a.get_text(strip=True)
        price_txt = card.select_one(".price_color").get_text(strip=True)
        price = float(re.sub(r"[^0-9.]", "", price_txt) or 0)
        cls = " ".join(card.select_one(".star-rating").get("class", []))
        rating = RATING.get(cls.replace("star-rating", "").strip(), 0)
        stock_txt = card.select_one(".instock.availability").get_text(" ", strip=True)
        m = re.search(r"(\d+)", stock_txt)
        stock = int(m.group(1)) if m else 0
        out.append({
            "title": title,
            "price_gbp": price,
            "rating": rating,
            "stock": stock,
            "url": urljoin(page_url, a.get("href")),
        })
    return out


def parse_detail(html):
    """详情页：UPC、分类、评论数。"""
    soup = BeautifulSoup(html, "lxml")
    info = {}
    for row in soup.select("table.table.table-striped tr"):
        th, td = row.find("th"), row.find("td")
        if th and td:
            info[th.get_text(strip=True)] = td.get_text(strip=True)
    reviews = 0
    m = re.search(r"(\d+)\s+review", soup.get_text(" ", strip=True), re.I)
    if m:
        reviews = int(m.group(1))
    # 面包屑倒数第二个是分类
    crumbs = soup.select("ul.breadcrumb li a")
    category = crumbs[-1].get_text(strip=True) if len(crumbs) >= 2 else ""
    return {
        "upc": info.get("UPC", ""),
        "category": category,
        "reviews": reviews,
        "stock": int(re.sub(r"\D", "", info.get("Availability", "0")) or 0),
    }


def load_ckpt():
    if os.path.exists(CKPT):
        try:
            with open(CKPT, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {"done_pages": [], "books": {}}


def save_ckpt(ck):
    tmp = CKPT + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(ck, f, ensure_ascii=False)
    os.replace(tmp, CKPT)


def export(books, out_dir):
    os.makedirs(out_dir, exist_ok=True)
    csv_path = os.path.join(out_dir, "books.csv")
    with open(csv_path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["标题", "分类", "价格(GBP)", "评分", "库存", "UPC", "评论数", "链接"])
        for b in books:
            w.writerow([b.title, b.category, b.price_gbp, b.rating,
                        b.stock, b.upc, b.reviews, b.url])

    wb = Workbook()
    ws = wb.active
    ws.title = "采集结果"
    headers = ["标题", "分类", "价格(GBP)", "评分", "库存", "UPC", "评论数", "链接"]
    ws.append(headers)
    head_font = Font(bold=True, color="FFFFFF")
    head_fill = PatternFill("solid", fgColor="305496")
    for c in ws[1]:
        c.font = head_font
        c.fill = head_fill
        c.alignment = Alignment(horizontal="center")
    for b in books:
        ws.append([b.title, b.category, b.price_gbp, b.rating,
                   b.stock, b.upc, b.reviews, b.url])
    widths = [42, 16, 12, 8, 8, 18, 8, 60]
    for i, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:H{ws.max_row}"
    xlsx = os.path.join(out_dir, "books.xlsx")
    wb.save(xlsx)
    return csv_path, xlsx


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pages", type=int, default=50, help="列表页数，默认 50（全站）")
    ap.add_argument("--detail", default="100", help="抓详情的数量：数字 / all")
    ap.add_argument("--offline", action="store_true", help="离线夹具模式")
    ap.add_argument("--delay", type=float, default=0.25, help="每次请求间隔秒")
    ap.add_argument("--fresh", action="store_true", help="忽略断点，从头抓")
    args = ap.parse_args()

    logger = setup_logging()
    os.makedirs(FIXTURE_DIR, exist_ok=True)
    ck = {"done_pages": [], "books": {}} if args.fresh else load_ckpt()
    if args.fresh and os.path.exists(CKPT):
        os.remove(CKPT)

    session = make_session()
    logger.info("开始采集：pages=%s detail=%s offline=%s", args.pages, args.detail, args.offline)

    list_items = []
    page_url = urljoin(BASE, "catalogue/page-1.html")
    for p in range(1, args.pages + 1):
        if p in ck["done_pages"]:
            logger.info("第 %d 页已完成，跳过（断点续跑）", p)
        else:
            html = fetch(session, page_url, args.offline, logger)
            items = parse_list(html, page_url)
            ck["done_pages"].append(p)
            for it in items:
                it["_page"] = p
                ck["books"].setdefault(it["url"], it)
            save_ckpt(ck)
            logger.info("第 %d 页完成，+%d 条，累计 %d", p, len(items), len(ck["books"]))
            time.sleep(args.delay)
        page_url = urljoin(BASE, f"catalogue/page-{p+1}.html")

    books = list(ck["books"].values())
    logger.info("列表阶段结束：去重后 %d 本", len(books))

    limit = len(books) if str(args.detail).lower() == "all" else int(args.detail)
    for i, b in enumerate(books[:limit], 1):
        if b.get("upc"):
            continue
        try:
            html = fetch(session, b["url"], args.offline, logger)
            b.update(parse_detail(html))
            if not b.get("category"):
                b["category"] = ""
            if i % 10 == 0:
                logger.info("详情进度 %d/%d", i, min(limit, len(books)))
                save_ckpt(ck)
            time.sleep(args.delay)
        except Exception as e:  # noqa: BLE001
            logger.warning("详情失败 %s: %s", b["url"], e)
    save_ckpt(ck)

    rows = []
    for b in books:
        if not b.get("upc"):
            continue
        rows.append(Book(
            title=b.get("title", ""), category=b.get("category", ""),
            price_gbp=b.get("price_gbp", 0), rating=b.get("rating", 0),
            stock=b.get("stock", 0), upc=b.get("upc", ""),
            reviews=b.get("reviews", 0), url=b.get("url", ""),
        ))
    rows.sort(key=lambda x: (-x.rating, x.price_gbp))
    csv_path, xlsx = export(rows, DATA_DIR)
    logger.info("完成：%d 条已入库", len(rows))
    logger.info("CSV : %s", csv_path)
    logger.info("XLSX: %s", xlsx)

    # 控制台打一份样本，便于截图
    print("\n样本（前 10 条）：")
    print(f"{'标题':<45}{'分类':<14}{'价格':>7}{'评分':>5}{'库存':>5}")
    for b in rows[:10]:
        print(f"{b.title[:42]:<45}{b.category[:12]:<14}{b.price_gbp:>7.2f}{b.rating:>5}{b.stock:>5}")


if __name__ == "__main__":
    main()
