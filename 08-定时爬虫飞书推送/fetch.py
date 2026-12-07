# -*- coding: utf-8 -*-
"""fetch.py — 抓取（UA 标识 / 超时 / 指数退避重试 / 请求间隔 >=1s）。

只负责把一个 URL 的 HTML 文本拿回来；失败重试最多 3 次（1s/2s/4s）。
调用方（crawler）控制单轮页数上限，不在这里抓整站。
"""
import re
import time
import urllib.request
import urllib.error

UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/120.0 Safari/537.36 demo-crawler; "
      "contact: crawler-ops@example.com")  # 联系方式占位，生产换成真实联系邮箱

MIN_INTERVAL = 1.0  # 秒，礼貌抓取
_last_request_ts = 0.0


class FetchError(Exception):
    pass


def _throttle():
    """请求间隔 >= MIN_INTERVAL。"""
    global _last_request_ts
    wait = MIN_INTERVAL - (time.monotonic() - _last_request_ts)
    if wait > 0:
        time.sleep(wait)
    _last_request_ts = time.monotonic()


def _opener_for(url):
    """指向本机（测试夹具）时不走代理，其余交给系统代理。"""
    m = re.match(r"https?://([^/:]+)", url)
    host = m.group(1) if m else ""
    if host in ("127.0.0.1", "localhost", "::1"):
        return urllib.request.build_opener(
            urllib.request.ProxyHandler({}))
    return urllib.request.build_opener()


def fetch_page(url, timeout=15, retries=3):
    """抓单个 URL → HTML 文本；失败指数退避重试，最终失败抛 FetchError。"""
    backoffs = [1, 2, 4]
    last_err = None
    opener = _opener_for(url)
    for attempt in range(retries):
        try:
            _throttle()
            req = urllib.request.Request(
                url, headers={"User-Agent": UA,
                              "Accept": "text/html,application/xhtml+xml"})
            with opener.open(req, timeout=timeout) as resp:
                if resp.status != 200:
                    raise FetchError("HTTP %d" % resp.status)
                return resp.read().decode("utf-8", errors="replace")
        except Exception as e:  # noqa: BLE001 网络类异常一律重试
            last_err = e
            if attempt < retries - 1:
                time.sleep(backoffs[attempt])
    raise FetchError("fetch failed after %d retries: %s" % (retries, last_err))
