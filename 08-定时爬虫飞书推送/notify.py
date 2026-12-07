# -*- coding: utf-8 -*-
"""notify.py — 飞书自定义机器人卡片推送。

铁律：
  · webhook 地址只从环境变量 FEISHU_WEBHOOK_URL 读；代码/日志/产物不得出现完整 URL
  · 日志打码只留后 6 位
  · 先判 HTTP 再判 body：{"code":0} 才算成功；code=9499 限流要退避不误判成功
  · 连续失败重试 3 次（1s/2s/4s），最终失败 raise
"""
import json
import os
import re
import time
import urllib.request
import urllib.error


class NotifyError(Exception):
    pass


def get_webhook_url():
    url = os.environ.get("FEISHU_WEBHOOK_URL", "").strip()
    if not url:
        raise NotifyError("env FEISHU_WEBHOOK_URL not set")
    return url


def _is_local(url):
    """webhook 指向本机（测试 mock）时不走代理。"""
    host = re.split(r"//|/", url)[-1].split(":")[0] \
        if "//" in url else ""
    # 直接匹配 host 段
    m = re.match(r"https?://([^/:]+)", url)
    host = m.group(1) if m else ""
    return host in ("127.0.0.1", "localhost", "::1")


def _opener_for(url):
    if _is_local(url):
        return urllib.request.build_opener(
            urllib.request.ProxyHandler({}))  # 本地 mock 禁代理
    return urllib.request.build_opener()  # 生产交给系统代理


def mask_url(url):
    """打码：只留后 6 位。"""
    return "****%s" % url[-6:] if len(url) > 6 else "****"


def build_card(new_items, updated_items, fetched_at):
    """组装飞书卡片（标题、计数、前 5 条明细、其余指向 state.db）。"""
    lines = []
    if new_items:
        lines.append("🆕 **新增 %d 条**（%s）" % (len(new_items), fetched_at))
        for it in new_items[:5]:
            lines.append("- %s — £%s · %d星 · key=%s · 首见 %s"
                         % (it["title"], it["price"], it["rating"],
                            it["key"], it["first_seen"]))
        if len(new_items) > 5:
            lines.append("…另有 %d 条见 state.db" % (len(new_items) - 5))
    if updated_items:
        lines.append("" if not new_items else "")
        lines.append("🔄 **变更 %d 条**" % len(updated_items))
        for it in updated_items[:5]:
            lines.append("- %s — £%s · key=%s · 原 hash→新 hash（%s）"
                         % (it["title"], it["price"], it["key"],
                            it["_old_hash"][:8] + "→" + it["_new_hash"][:8]))
        if len(updated_items) > 5:
            lines.append("…另有 %d 条见 state.db" % (len(updated_items) - 5))
    if not lines:
        lines.append("本轮无新增/变更。")
    return {
        "msg_type": "interactive",
        "card": {
            "header": {
                "title": {"tag": "plain_text",
                          "content": "📚 books.toscrape 增量监控"},
                "template": "blue",
            },
            "elements": [
                {"tag": "div", "text": {"tag": "lark_md", "content": "\n".join(lines)}},
                {"tag": "note", "elements": [
                    {"tag": "plain_text",
                     "content": "去重键=详情页 URL；content_hash=标题+价格+评分 规范化哈希"}],
                },
            ],
        },
    }


def send_card(url, payload, retries=3):
    """POST webhook；先判 HTTP 再判 body；失败重试 1s/2s/4s。"""
    backoffs = [1, 2, 4]
    last = None
    for attempt in range(retries):
        try:
            data = json.dumps(payload).encode("utf-8")
            req = urllib.request.Request(
                url, data=data,
                headers={"Content-Type": "application/json"})
            opener = _opener_for(url)
            try:
                with opener.open(req, timeout=10) as resp:
                    code = resp.status
                    body = resp.read().decode("utf-8", errors="replace")
            except urllib.error.HTTPError as e:
                code, body = e.code, ""
                last = "HTTP %d" % code
            if code != 200:
                last = last or "HTTP %d" % code
                raise NotifyError(last)
            obj = json.loads(body)
            # 先判 HTTP 再判 body：code!=0 一律失败
            if obj.get("code") != 0:
                msg = obj.get("msg") or body
                if obj.get("code") == 9499:
                    last = "rate-limited(9499): %s" % msg
                    raise NotifyError(last)  # 限流 → 退避重试，不误判成功
                last = "feishu code=%s (%s)" % (obj.get("code"), msg)
                raise NotifyError(last)
            return True
        except NotifyError as e:
            last = str(e)
            if attempt < retries - 1:
                time.sleep(backoffs[attempt])
        except Exception as e:  # noqa: BLE001
            last = "%s: %s" % (type(e).__name__, e)
            if attempt < retries - 1:
                time.sleep(backoffs[attempt])
    raise NotifyError("push failed after %d retries: %s" % (retries, last))


def push_card(new_items, updated_items, fetched_at, log=print):
    """完整推送流程；webhook 只走环境变量，日志打码。"""
    url = get_webhook_url()
    log("[notify] POST webhook %s" % mask_url(url))
    payload = build_card(new_items, updated_items, fetched_at)
    send_card(url, payload)
    return payload
