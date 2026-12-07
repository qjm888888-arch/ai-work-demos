# -*- coding: utf-8 -*-
"""crawler.py — CLI 主入口：定时采集 → 去重增量 → 飞书卡片推送。

用法：
  python crawler.py --once                       抓一轮（默认 3 页）
  python crawler.py --once --dry-run             只抓不发，打印将推送内容
  python crawler.py --loop --interval 3600       常驻轮询
  可选：--base-url http://127.0.0.1:PORT  --db out\\state.db  --out out
        --pages 3  --always-notify（空轮也推送）

退出码：0 成功 / 3 已有实例在跑 / 1 运行失败（推送终败、日志落 out\\run.log）
"""
import argparse
import os
import subprocess
import sys
import time

import fetch
import notify
import parse
import store

MAX_PAGES = 3  # 单轮页数上限，防跑飞
LOCK_FILENAME = "crawler.lock"


def acquire_lock(out_dir):
    """单实例锁：写 PID；已有活实例 → 返回 (False, msg)；陈旧锁自动清理。

    Windows 下 os.kill(pid,0) 不可靠，用 tasklist 判活。不 kill 别人。
    """
    lock_path = os.path.join(out_dir, LOCK_FILENAME)
    if os.path.exists(lock_path):
        try:
            pid = int(open(lock_path).read().strip())
        except ValueError:
            pid = None
        if pid is not None and _pid_alive(pid):
            return False, ("already running (pid %d holds lock %s)"
                           % (pid, lock_path))
        print("[lock] stale lock removed (pid=%s not alive)" % pid)
    os.makedirs(out_dir, exist_ok=True)
    with open(lock_path, "w") as f:
        f.write(str(os.getpid()))
    return True, lock_path


def _pid_alive(pid):
    """跨平台判活：Windows 用 tasklist（os.kill(pid,0) 不可靠），
    类 Unix 用 os.kill(pid, 0)。"""
    if os.name == "nt":
        try:
            out = subprocess.run(["tasklist", "/FI", "PID eq %d" % pid,
                                  "/NH", "/FO", "CSV"],
                                 capture_output=True, text=True,
                                 errors="replace", timeout=10).stdout
            return ("%d" % pid) in out
        except Exception:  # noqa: BLE001
            return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True  # 进程存在但无权限发信号
    return True


def release_lock(out_dir):
    lock_path = os.path.join(out_dir, LOCK_FILENAME)
    try:
        if os.path.exists(lock_path):
            pid = open(lock_path).read().strip()
            if pid == str(os.getpid()):
                os.remove(lock_path)
    except OSError:
        pass


def crawl_once(base_url, db_path, pages=MAX_PAGES):
    """抓一轮 → (items, parse_errors)。fetch 失败抛 FetchError（整轮失败）。"""
    items, errors = [], 0
    for p in range(1, pages + 1):
        url = base_url.rstrip("/") + "/page-%d.html" % p
        html = fetch.fetch_page(url)
        page_items, page_errs = parse.parse_list_page(html, url)
        items.extend(page_items)
        errors += page_errs
    for it in items:
        it["_hash"] = parse.content_hash(it["title"], it["price"],
                                          it["rating"])
    return items, errors


def run_once(args, release_lock_flag=True):
    """release_lock_flag=False → 常驻模式：锁一直持有到进程退出。"""
    out_dir = args.out
    ok, lock_msg = acquire_lock(out_dir)
    if not ok:
        print(lock_msg)
        return 3
    conn = None
    try:
        db_path = args.db or os.path.join(out_dir, "state.db")
        os.makedirs(out_dir, exist_ok=True)
        t0 = time.time()
        fetched_at = time.strftime("%Y-%m-%d %H:%M:%S")

        def _finish(pushed, rc=0):
            line = ("%s fetched=%d parse_errors=%d new=%d updated=%d "
                    "unchanged=%d push=%s %.1fs"
                    % (fetched_at, len(_items), _parse_errors,
                       len(_new_list), len(_updated_list), _unchanged,
                       pushed, time.time() - t0))
            with open(os.path.join(out_dir, "run.log"), "a",
                      encoding="utf-8") as f:
                f.write(line + "\n")
            print("[log] " + line)
            return rc

        conn = store.connect(db_path)
        items, parse_errors = crawl_once(args.base_url, db_path, args.pages)
        _items, _parse_errors = items, parse_errors
        new_list, updated_list, unchanged = store.upsert(conn, items)
        _new_list, _updated_list, _unchanged = new_list, updated_list, unchanged

        has_diff = bool(new_list or updated_list)
        print("[run] fetched=%d parse_errors=%d new=%d updated=%d unchanged=%d"
              % (len(items), parse_errors, len(new_list), len(updated_list),
                 unchanged))

        if args.dry_run:
            print("[dry-run] card:")
            print(notify.build_card(new_list, updated_list, fetched_at)
                  ["card"]["elements"][0]["text"]["content"])
            return _finish("dry-run(not sent)")

        if not (has_diff or args.always_notify):
            return _finish("skip(empty round)")

        try:
            notify.push_card(new_list, updated_list, fetched_at)
            return _finish("ok")
        except notify.NotifyError as e:
            print("[notify] failed: %s" % e)
            return _finish("failed(%s)" % e, rc=1)
    except Exception as e:  # noqa: BLE001 抓取出错也落日志，退出码非 0
        print("[run] fatal: %s" % e)
        try:
            with open(os.path.join(out_dir, "run.log"), "a",
                      encoding="utf-8") as f:
                f.write("%s fetch_failed=%s\n" % (fetched_at, e))
        except Exception:  # noqa: BLE001
            pass
        return 1
    finally:
        try:
            if conn:
                conn.close()
        except Exception:  # noqa: BLE001
            pass
        if release_lock_flag:
            release_lock(out_dir)


def main():
    ap = argparse.ArgumentParser(description="books.toscrape 增量爬虫 + 飞书推送")
    ap.add_argument("--once", action="store_true", help="抓一轮")
    ap.add_argument("--loop", action="store_true", help="常驻轮询")
    ap.add_argument("--interval", type=int, default=3600, help="轮询间隔秒")
    ap.add_argument("--dry-run", action="store_true", help="只抓不发")
    ap.add_argument("--always-notify", action="store_true",
                    help="空轮也推送（默认空轮不打扰）")
    ap.add_argument("--base-url",
                    default="https://books.toscrape.com/catalogue/")
    ap.add_argument("--pages", type=int, default=MAX_PAGES,
                    help="单轮页数上限（默认 3）")
    ap.add_argument("--db", default=None, help="state.db 路径")
    ap.add_argument("--out", default="out", help="输出目录")
    args = ap.parse_args()

    if args.loop:
        rc = run_once(args, release_lock_flag=False)  # 首轮回即持锁到底
        if rc == 3:
            sys.exit(3)
        while True:
            rc = run_once(args, release_lock_flag=False)  # 锁已持有，acquire 直接复检通过
            if rc not in (0, 3):
                print("[loop] fatal rc=%d, exit" % rc)
                sys.exit(rc)
            time.sleep(args.interval)

    rc = run_once(args)
    if rc == 3:
        sys.exit(3)
    if rc != 0:
        sys.exit(rc)
    sys.exit(0)


if __name__ == "__main__":
    main()
