# -*- coding: utf-8 -*-
"""parse.py — 列表页解析（书名/价格/评分/详情页链接）。

容错：单条卡片解析失败只记 warn（parse_errors+1），不中断整轮。
去重键 = 详情页 URL（站内 ID 天然稳定）。
"""
import hashlib
import json
import re
from urllib.parse import urljoin

RATING_WORDS = {"One": 1, "Two": 2, "Three": 3, "Four": 4, "Five": 5}

ITEM_RE = re.compile(
    r'<article class="product_pod">(.*?)</article>', re.S)
TITLE_RE = re.compile(r'<h3>.*?<a[^>]*title="([^"]*)"', re.S)
PRICE_RE = re.compile(r'<p class="price_color">(.*?)</p>', re.S)
LINK_RE = re.compile(r'<h3>.*?<a[^>]*href="([^"]*)"', re.S)
RATING_RE = re.compile(r'<p class="star-rating\s+([A-Za-z]+)"')


def _norm_title(s):
    return " ".join(s.split()).strip().lower()


def _norm_price(s):
    """去掉货币符号与空白 → "51.77"。"""
    return re.sub(r"[^\d.]", "", s.replace("£", "")).strip()


def content_hash(title, price, rating):
    """只哈希「规范化标题+价格+评分」，不哈希整页 HTML
    （广告/时间戳一变整页 hash 全变，会把一切都误判成 updated）。"""
    payload = json.dumps(
        [_norm_title(title), _norm_price(price), str(rating)],
        ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


def parse_list_page(html_text, base_url):
    """→ (items, parse_errors)。items: {title, price, rating, url}，url 为绝对详情页 URL。"""
    items, errors = [], 0
    for i, block in enumerate(ITEM_RE.findall(html_text)):
        try:
            title = TITLE_RE.search(block).group(1)
            price = _norm_price(PRICE_RE.search(block).group(1).strip())
            href = LINK_RE.search(block).group(1)
            m = RATING_RE.search(block)
            rating = RATING_WORDS.get(m.group(1) if m else "", 0)
            url = urljoin(base_url, href)
            if not (title and price and url and rating in RATING_WORDS.values()):
                raise ValueError("missing field")
            items.append({"title": " ".join(title.split()),
                          "price": price, "rating": rating, "url": url})
        except Exception as e:  # noqa: BLE001 单条失败只记 warn
            errors += 1
            print("[parse] warn: card #%d failed: %s" % (i, e))
    return items, errors
