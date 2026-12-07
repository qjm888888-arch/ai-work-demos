# -*- coding: utf-8 -*-
"""store.py — SQLite 去重/增量（WAL，with conn 写事务）。

items(key TEXT PRIMARY KEY, title, price, rating, url, first_seen,
       last_seen, content_hash)
  · key = 详情页 URL（稳定）
  · 首次出现 → new；hash 变 → updated；hash 同 → unchanged（不推送）
不每次全量重写 JSON，状态全在 state.db。
"""
import sqlite3
import time

SCHEMA = """
CREATE TABLE IF NOT EXISTS items (
    key          TEXT PRIMARY KEY,
    title        TEXT,
    price        TEXT,
    rating       INTEGER,
    url          TEXT,
    first_seen   TEXT,
    last_seen    TEXT,
    content_hash TEXT
);
CREATE INDEX IF NOT EXISTS idx_items_hash ON items(content_hash);
"""


def connect(db_path):
    conn = sqlite3.connect(db_path, timeout=10)
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    conn.executescript(SCHEMA)
    return conn


def upsert(conn, items):
    """一轮 items 入仓 → (new_list, updated_list, unchanged_count)。

    每条 diff 带 key/first_seen/_old_hash/_new_hash 供推送卡片。
    同一轮内 URL 重复按首次出现计（dict 去重）。
    """
    seen = {}
    for it in items:
        seen.setdefault(it["url"], it)
    new, updated, unchanged = [], [], 0
    now = time.strftime("%Y-%m-%d %H:%M:%S")
    with conn:  # 写事务
        for key, it in seen.items():
            h = it["_hash"]
            row = conn.execute(
                "SELECT content_hash, first_seen FROM items WHERE key=?",
                (key,)).fetchone()
            if row is None:
                new.append(dict(it, key=key, first_seen=now,
                                _old_hash=None, _new_hash=h))
                conn.execute(
                    "INSERT INTO items(key,title,price,rating,url,"
                    "first_seen,last_seen,content_hash) "
                    "VALUES(?,?,?,?,?,?,?,?)",
                    (key, it["title"], it["price"], it["rating"], it["url"],
                     now, now, h))
            elif row[0] != h:
                updated.append(dict(it, key=key, first_seen=row[1],
                                    _old_hash=row[0], _new_hash=h))
                conn.execute(
                    "UPDATE items SET title=?,price=?,rating=?,url=?,"
                    "last_seen=?,content_hash=? WHERE key=?",
                    (it["title"], it["price"], it["rating"], it["url"],
                     now, h, key))
            else:
                unchanged += 1
    return new, updated, unchanged


def fetch_all(conn):
    """库里全部条目（运维查询）。"""
    rows = conn.execute(
        "SELECT key,title,price,rating,url,first_seen,last_seen,content_hash "
        "FROM items").fetchall()
    return [dict(zip(("key", "title", "price", "rating", "url", "first_seen",
                      "last_seen", "content_hash"), r)) for r in rows]
