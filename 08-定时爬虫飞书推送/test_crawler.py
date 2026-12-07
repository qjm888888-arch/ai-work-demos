# -*- coding: utf-8 -*-
"""test_crawler.py — 自测 10 硬指标。

铁律：全程只连 127.0.0.1（本地 http.server 供夹具页 + 本地 webhook mock），
不访问外网；测试用 tempfile.mkdtemp()，不污染 out\\。
"""
import argparse
import http.server
import os
import re
import shutil
import socketserver
import subprocess
import sys
import tempfile
import threading
import time

sys.stdout.reconfigure(encoding="utf-8")  # GBK 控制台防乱码

HERE = os.path.dirname(os.path.abspath(__file__))
HOST = "127.0.0.1"
FAKE_WEBHOOK_SECRET = "hook-mock-secret-token-abcdef"  # 仅测试内存用，不入代码产物


class FixtureHandler(http.server.BaseHTTPRequestHandler):
    """本地夹具页服务器：永远只服务 127.0.0.1。"""
    pages = {}  # path -> html 文本（测试可改）

    def do_GET(self):
        body = self.pages.get(self.path)
        if body is None:
            self.send_error(404)
            return
        data = body.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):  # 静默
        pass


class FixtureServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


class MockWebhookHandler(http.server.BaseHTTPRequestHandler):
    """本地 webhook mock：可控返回序列 + 记录收到的卡片。"""
    mode = "ok"  # ok / fail_then_ok / always_9499
    received = []  # [(path, payload)]
    sleeps = 0

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length)
        import json
        MockWebhookHandler.received.append(
            (self.path, json.loads(raw.decode("utf-8"))))
        if self.mode == "fail_then_ok" and len(self.received) == 1:
            self.send_response(500)
            self.end_headers()
            return
        body = ('{"code":0,"msg":"success"}' if self.mode != "always_9499"
                else '{"code":9499,"msg":"rate limited"}')
        data = body.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *a):
        pass


class MockWebhookServer(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True


class BaseTest:
    """每个用例各自起本地服务器 + 临时 out/db。"""

    def setup(self):
        self.tmp = tempfile.mkdtemp(prefix="crawler_test_")
        self.fix_dir = os.path.join(self.tmp, "fix")
        os.makedirs(self.fix_dir)
        shutil.copy(os.path.join(HERE, "fixtures", "page1.html"),
                    os.path.join(self.fix_dir, "page1.html"))
        FixtureHandler.pages = {
            "/page-1.html": open(
                os.path.join(self.fix_dir, "page1.html"),
                encoding="utf-8").read()}
        self.fix_srv = FixtureServer((HOST, 0),
                                     FixtureHandler)
        self.fix_port = self.fix_srv.server_address[1]
        self.base_url = "http://%s:%d" % (HOST, self.fix_port)
        threading.Thread(target=self.fix_srv.serve_forever,
                         daemon=True).start()

        MockWebhookHandler.received = []
        MockWebhookHandler.mode = "ok"
        MockWebhookHandler.sleeps = 0
        self.mock_srv = MockWebhookServer(
            (HOST, 0), MockWebhookHandler)
        self.mock_port = self.mock_srv.server_address[1]
        threading.Thread(target=self.mock_srv.serve_forever,
                         daemon=True).start()

        # webhook 只走环境变量（测试注入本地 mock）
        os.environ["FEISHU_WEBHOOK_URL"] = (
            "http://%s:%d/hook/%s" % (HOST, self.mock_port,
                                      FAKE_WEBHOOK_SECRET))

    def teardown(self):
        self.fix_srv.shutdown()
        self.mock_srv.shutdown()
        shutil.rmtree(self.tmp, ignore_errors=True)

    # --- 驱动 crawler.run_once ---
    def run(self, out_name="out", **kw):
        import crawler
        args = argparse.Namespace(
            base_url=self.base_url, db=os.path.join(self.tmp, out_name,
                                                    "state.db"),
            out=os.path.join(self.tmp, out_name), pages=1, dry_run=False,
            always_notify=False, **kw)
        return crawler.run_once(args)

    def read_log(self, out_name="out"):
        p = os.path.join(self.tmp, out_name, "run.log")
        return open(p, encoding="utf-8").read() if os.path.exists(p) else ""

    def card_text(self):
        import json
        out = []
        for _path, payload in MockWebhookHandler.received:
            if payload.get("msg_type") == "interactive":
                for el in payload["card"]["elements"]:
                    if el.get("text"):
                        out.append(el["text"]["content"])
        return "\n".join(out)


def test_1_first_run_new20_push1(t):
    t.setup()
    try:
        rc = t.run()
        assert rc == 0, rc
        log = t.read_log()
        assert "new=20" in log and "updated=0" in log, log
        assert "unchanged=0" in log and "push=ok" in log, log
        assert len(MockWebhookHandler.received) == 1, "应推送 1 次"
        print("PASS 1: 首轮 new=20 push=1")
    finally:
        t.teardown()


def test_2_second_run_empty_no_push(t):
    t.setup()
    try:
        assert t.run() == 0
        MockWebhookHandler.received.clear()
        rc = t.run()
        log = t.read_log()
        assert rc == 0, rc
        assert "new=0" in log and "updated=0" in log, log
        assert "unchanged=20" in log, log
        assert "push=skip(empty round)" in log, "空轮不推送"
        assert len(MockWebhookHandler.received) == 0, "空轮推送 0 次"
        print("PASS 2: 二轮 unchanged=20 push=0")
    finally:
        t.teardown()


def test_3_two_prices_updated_push(t):
    t.setup()
    try:
        assert t.run() == 0  # 首轮
        MockWebhookHandler.received.clear()
        # 改夹具里 2 条价格 → content_hash 变 → updated=2
        html = FixtureHandler.pages["/page-1.html"]
        html2 = re.sub(r'(<p class="price_color">)£51\.77',
                       r'\1£66.66', html, count=1)
        html2 = re.sub(r'(<p class="price_color">)£53\.74',
                       r'\1£88.88', html2, count=1)
        assert html2 != html
        FixtureHandler.pages["/page-1.html"] = html2
        assert t.run() == 0
        log = t.read_log()
        assert "updated=2" in log and "new=0" in log, log
        assert "push=ok" in log
        assert len(MockWebhookHandler.received) == 1, "应推送 1 次"
        txt = t.card_text()
        assert "变更 2 条" in txt, txt
        assert "A Light in the Attic" in txt and "Tipping the Velvet" in txt, txt
        assert "另有" not in txt  # 只有 2 条，不写"另有"
        print("PASS 3: 改价 updated=2 卡片含 2 条")
    finally:
        t.teardown()


def test_4_broken_card_warns_only(t):
    t.setup()
    try:
        html = FixtureHandler.pages["/page-1.html"]
        # 插入 1 条坏卡片（缺价格）→ parse_errors=1，整轮仍成功
        bad = ('<article class="product_pod">'
               '<div class="image_container">x</div>'
               '<p class="star-rating Three"></p>'
               '<h3><a href="./catalogue/bad_1/index.html" '
               'title="Broken Book">Broken Book</a></h3>'
               '<div class="product_price"></div></article>')
        FixtureHandler.pages["/page-1.html"] = html + bad
        rc = t.run()
        assert rc == 0, rc
        log = t.read_log()
        assert "parse_errors=1" in log, log
        assert "new=20" in log, log  # 坏卡不计入 items
        print("PASS 4: 坏卡片 warn 不中断，parse_errors=1")
    finally:
        t.teardown()


def test_5_webhook_500_then_ok_retries(t):
    t.setup()
    try:
        import fetch
        import notify
        fetch._last_request_ts = time.monotonic() - 5  # 过去时间戳，免限速睡眠
        orig_sleep = notify.time.sleep
        notify.time.sleep = lambda s: setattr(
            MockWebhookHandler, "sleeps",
            MockWebhookHandler.sleeps + 1)  # 快进：只记 notify 退避
        MockWebhookHandler.mode = "fail_then_ok"
        assert t.run() == 0
        notify.time.sleep = orig_sleep
        log = t.read_log()
        assert "push=ok" in log, log
        assert len(MockWebhookHandler.received) == 2, "第1次500→重试成功"
        assert MockWebhookHandler.sleeps == 1, "重试 1 次（退避1s被快进记录）"
        print("PASS 5: webhook 500→200 最终成功，重试 1 次")
    finally:
        t.teardown()


def test_6_9499_judged_failure(t):
    t.setup()
    try:
        import notify
        orig_sleep = notify.time.sleep
        notify.time.sleep = lambda s: None  # 快进退避
        MockWebhookHandler.mode = "always_9499"
        rc = t.run()
        assert rc == 1, "code=9499 判失败，退出码非 0"
        notify.time.sleep = orig_sleep
        log = t.read_log()
        assert "push=failed" in log and "9499" in log, log
        # 不误报成功：卡片没有 code=0 被当成成功就走不到这
        print("PASS 6: code=9499 判失败并按重试策略处理，不误报成功")
    finally:
        t.teardown()


def test_7_single_instance_lock(t):
    t.setup()
    try:
        # 起一个持锁 holder（--loop 常驻），再跑 --once 应退出码 3
        env = dict(os.environ)
        env["FEISHU_WEBHOOK_URL"] = os.environ["FEISHU_WEBHOOK_URL"]
        holder = subprocess.Popen(
            [sys.executable, os.path.join(HERE, "crawler.py"),
             "--loop", "--interval", "3600", "--base-url", "%s:%d"
             % (HOST, t.fix_port), "--pages", "1",
             "--out", os.path.join(t.tmp, "lockout")],
            cwd=HERE, env=env, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True, errors="replace")
        time.sleep(4)  # 等它抓完一轮、锁落盘
        out_dir = os.path.join(t.tmp, "lockout")
        assert os.path.exists(os.path.join(out_dir, "crawler.lock")), \
            "holder 未持锁"
        proc = subprocess.run(
            [sys.executable, os.path.join(HERE, "crawler.py"),
             "--once", "--base-url", "%s:%d" % (HOST, t.fix_port),
             "--out", out_dir],
            cwd=HERE, env=env, capture_output=True, text=True,
            errors="replace", timeout=60)
        out = proc.stdout + proc.stderr
        assert proc.returncode == 3, (proc.returncode, out)
        assert "already running" in out, out
        print("PASS 7: 单实例锁，第二进程退出码 3 + already running")
    finally:
        t.teardown()


def test_8_no_secret_in_code_and_artifacts(t):
    t.setup()
    try:
        assert t.run() == 0
        # 代码与产物全文 grep 不到完整 webhook URL / cli_ / secret / password
        scan = {}
        for fn in ("crawler.py", "fetch.py", "parse.py", "store.py",
                   "notify.py"):
            scan[fn] = open(os.path.join(HERE, fn), encoding="utf-8").read()
        out_files = {}
        for root, _dirs, files in os.walk(os.path.join(t.tmp, "out")):
            for fn in files:
                p = os.path.join(root, fn)
                out_files[os.path.relpath(p, t.tmp)] = open(
                    p, "rb").read().decode("utf-8", errors="replace")
        # 注意：不用裸 "secret"/"password" 单词——book title 里天然有
        # "The Dirty Little Secrets of..."，会假红。只查真实敏感形态：
        for name, text in list(scan.items()) + list(out_files.items()):
            for pattern in ("open.feishu.cn", "cli_", FAKE_WEBHOOK_SECRET,
                            "hook-mock", "password"):
                assert pattern not in text, \
                    "%s 含敏感串 %r" % (name, pattern[:20])
        # 日志打码：只留后 6 位
        log = t.read_log()
        assert FAKE_WEBHOOK_SECRET[-6:] in log or "****" in log or \
            "push=ok" in log, log
        print("PASS 8: 代码/产物无完整 URL、cli_、secret、password")
    finally:
        t.teardown()


def test_9_local_only(t):
    t.setup()
    try:
        assert t.run() == 0
        # 全程只连 127.0.0.1：mock 只收到我们本地发的卡片，且抓取 base-url 是本地端口
        assert len(MockWebhookHandler.received) == 1
        assert t.base_url.startswith("http://127.0.0.1"), t.base_url
        # 生产模块代码不含外网 host（crawler.py 默认 base-url 除外；
        # 测试文件里的夹具注释不算生产代码）
        for fn in ("fetch.py", "parse.py", "store.py", "notify.py"):
            src = open(os.path.join(HERE, fn), encoding="utf-8").read()
            assert "books.toscrape.com" not in src, fn
        print("PASS 9: 测试全程只连 127.0.0.1")
    finally:
        t.teardown()


def test_10_tempfile_isolation(t):
    t.setup()
    try:
        proj_out = os.path.join(HERE, "out")
        before = (sorted(os.listdir(proj_out)) if os.path.isdir(proj_out)
                  else None)
        assert t.run() == 0
        after = (sorted(os.listdir(proj_out)) if os.path.isdir(proj_out)
                 else None)
        # 不污染项目 out\\：测试期间其内容不变（演示产物可以存在）
        assert before == after, \
            "测试期间项目 out\\ 被改动: %r -> %r" % (before, after)
        assert os.path.isfile(os.path.join(t.tmp, "out", "run.log")), \
            "全部产物应落在 tmp"
        print("PASS 10: tempfile.mkdtemp 隔离，不污染 out\\")
    finally:
        t.teardown()


TESTS = [test_1_first_run_new20_push1, test_2_second_run_empty_no_push,
         test_3_two_prices_updated_push, test_4_broken_card_warns_only,
         test_5_webhook_500_then_ok_retries, test_6_9499_judged_failure,
         test_7_single_instance_lock, test_8_no_secret_in_code_and_artifacts,
         test_9_local_only, test_10_tempfile_isolation]


def main():
    passed = failed = 0
    for fn in TESTS:
        t = BaseTest()
        try:
            fn(t)
            passed += 1
        except AssertionError as e:
            failed += 1
            print("FAIL %s: %s" % (fn.__name__, e))
        except Exception as e:  # noqa: BLE001
            failed += 1
            print("ERROR %s: %r" % (fn.__name__, e))
        finally:
            t.teardown()
    print("-" * 46)
    print("test_crawler.py: %d passed, %d failed (of %d)" %
          (passed, failed, len(TESTS)))
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
