# -*- coding: utf-8 -*-
"""make_data.py — 造三份「脏」数据 + ground_truth.json（全部虚构，自研演示素材）。

运行：python make_data.py            （默认写 data\）

结构（构造即真值，不手改 ground_truth）：
  订单明细.xlsx  300 行 = 240 精确对账 + 3 手续费容差 + 42 订单单边 + 10 整行重复 + 5 非法日期
  银行流水.csv   260 行 = 240 精确 + 3 容差(0.63%) + 17 流水单边（UTF-8 无 BOM）
  银行流水_gbk.csv 同内容 GBK 版（验编码回退链）
  供应商台账.xlsx 40 个供应商（规范名 + 别名 + 税号 + 开户行）

脏点：日期 4 格式；金额 ¥/逗号/全角/括号负数；供应商名别名与全半角；
流水户名前后空格；CSV 双编码。
"""
import argparse
import csv
import json
import pathlib
import random
from datetime import date, timedelta
from decimal import Decimal, ROUND_HALF_UP

ROOT = pathlib.Path(__file__).resolve().parent
SEED = 20261206

PREFIXES = ["柳州", "南宁", "桂林", "梧州", "北海", "防城港", "钦州", "贵港", "玉林", "百色"]
WORDS = ["鑫达建材", "宏图机械", "顺发贸易", "永信电子", "天成化工", "嘉禾食品",
         "瑞丰纺织", "兴达物流", "恒泰水电", "利安包装"]

# 供应商四元组：规范名 / 经营部 / 公司 / 光杆（别名归一到规范名）
SUPPLIERS = [(p + w + "有限公司", p + w + "经营部", p + w + "公司", p + w)
             for p in PREFIXES for w in WORDS]
ALIAS_MAP = {}
for tup in SUPPLIERS:
    for alias in tup[1:]:
        ALIAS_MAP[alias] = tup[0]

ILLEGAL_DATES = ["2026-02-30", "2026-13-01", "2026年02月30日", "2026/02/30",
                 "02-30-2026"]          # 2月30日等，datetime 校验必抛
BASE_DATE = date(2026, 11, 1)
NOTES = ["加急", "正常", "框架内", "待补发票", "线上订单", "预付款尾货", "常规",
         "客户改期", "免运费", "批量到货"]
SUMMARIES = ["货款", "手续费", "往来款", "报销", "服务费", "保证金", "退款", "预收"]


def fmt_date(d, style):
    """同一日期 4 种脏写法。"""
    if style == 0:
        return d.isoformat()                          # 2026-11-03
    if style == 1:
        return "%d/%d/%d" % (d.year, d.month, d.day)  # 2026/11/3
    if style == 2:
        return "%d年%d月%d日" % (d.year, d.month, d.day)
    return "%02d-%02d-%d" % (d.day, d.month, d.year)   # 日-月-年（2026-11-03 → 03-11-2026）


def fmt_amount(v, style):
    """同一金额 4 种脏写法（括号负数、全角）。"""
    s = format(v, "f")
    if style == 0:                                   # ¥1,234.56
        return "¥" + format(v, ",.2f")
    if style == 1:                                   # 1,234.56
        return format(v, ",.2f")
    if style == 2:                                   # １２３４.５６ 全角
        return format(v, "f").translate({ord(c): chr(ord(c) + 0xFEE0)
                                        for c in "0123456789."})
    # 括号负数：(1,234.56)
    neg = v < 0
    body = format(abs(v), ",.2f")
    return "(%s)" % body if neg else body


def dirty_name(canonical, rng):
    """供应商名脏化：别名 + 全半角混 + 前后空格。"""
    style = rng.randrange(4)
    if style == 0:
        name = canonical
    elif style == 1:
        name = ALIAS_DIRTY.get(canonical, canonical)  # 别名表
    elif style == 2:
        name = "".join(chr(ord(c) + 0xFEE0) if c.isascii() else c for c in canonical)
    else:
        name = rng.choice([canonical, ALIAS_DIRTY.get(canonical, canonical)])
    if rng.random() < 0.5:
        name = " " * rng.randrange(1, 3) + name + " " * rng.randrange(1, 3)
    return name


# 别名表（台账口径：规范名 → 可能的写法）——make_data 与 clean 共享一份
ALIAS_DIRTY = {}
for tup in SUPPLIERS:
    for alias in tup[1:]:
        ALIAS_DIRTY[tup[0]] = alias


def build():
    rng = random.Random(SEED)

    # ---------- 订单 300 行 ----------
    rows = []            # (订单号, 日期obj, 供应商规范名, Decimal金额, 备注)
    keys = set()        # (供应商, 日期) 已用键——保证对账键唯一，避免意外误配
    n_exact, n_fee, n_one = 240, 3, 42
    for i in range(n_exact + n_fee + n_one):        # 285 条保留订单
        sup = SUPPLIERS[i % 40][0]
        while True:                                  # 换日期直到键唯一
            d = BASE_DATE + timedelta(days=(i * 7 + rng.randrange(0, 3)) % 90)
            if (sup, d) not in keys:
                keys.add((sup, d))
                break
        amt = (Decimal(rng.randrange(50, 50000)) / 100).quantize(
            Decimal("0.01"), ROUND_HALF_UP)
        rows.append(("ORD%04d" % (i + 1), d, sup, amt,
                     rng.choice(NOTES)))

    # 3 条手续费容差订单：流水金额 = 订单 × 1.0063（0.63% 档）
    fee_rows = rows[n_exact:n_exact + n_fee]

    # 10 条整行重复（复制前 10 条，全部字段原样）
    dup_rows = [dict(zip(range(5), r)) for r in rows[:10]]

    # 5 条非法日期（其余字段正常）
    illeg_rows = []
    for j, bad in enumerate(ILLEGAL_DATES):
        sup = SUPPLIERS[(j * 3) % 40][0]
        illeg_rows.append(("ORD9%02d" % (j + 1), bad, sup,
                           (Decimal(1000 + j) / 1).quantize(Decimal("0.01")),
                           "日期已损坏"))

    # 落表：285 + 10 重复 + 5 非法 = 300（顺序打乱但构造计数不变）
    order_rows = rows + [r for r in rows[:10]] + illeg_rows
    rng.shuffle(order_rows)

    # ---------- 流水 260 行 ----------
    bank = []
    # 240 精确：镜像订单（日期/户名/金额独立脏化，归一后与订单一致）
    for i in range(n_exact):
        o_no, o_d, o_sup, o_amt, _ = rows[i]
        b_d = fmt_date(o_d, rng.randrange(4))
        b_name = dirty_name(o_sup, rng)
        b_amt = fmt_amount(o_amt, rng.randrange(4))
        bank.append((b_d, b_name, b_amt, rng.choice(SUMMARIES)))
    # 3 容差：同键，金额 0.63% 差
    for k, (o_no, o_d, o_sup, o_amt, _) in enumerate(fee_rows):
        fee_amt = (o_amt * Decimal("1.0063")).quantize(Decimal("0.01"),
                                                       ROUND_HALF_UP)
        bank.append((fmt_date(o_d, 2), dirty_name(o_sup, rng),
                     fmt_amount(fee_amt, rng.randrange(4)), "手续费"))
    # 17 流水单边：键不落在任何订单上
    for j in range(17):
        while True:
            sup = SUPPLIERS[rng.randrange(40)][0]
            d = BASE_DATE + timedelta(days=rng.randrange(0, 90))
            if (sup, d) not in keys:
                keys.add((sup, d))
                break
        bank.append((fmt_date(d, rng.randrange(4)), dirty_name(sup, rng),
                     fmt_amount((Decimal(rng.randrange(50, 50000)) / 100)
                                .quantize(Decimal("0.01")),
                                rng.randrange(4)),
                     rng.choice(SUMMARIES)))

    # ---------- 写文件 ----------
    data = ROOT / "data"
    data.mkdir(exist_ok=True)

    from openpyxl import Workbook
    wb = Workbook()
    ws = wb.active
    ws.title = "订单明细"
    ws.append(["订单号", "日期", "供应商", "金额", "备注"])
    for no, d, sup, amt, note in order_rows:
        date_cell = fmt_date(d, rng.randrange(4)) if isinstance(d, date) else d
        ws.append([no, date_cell, dirty_name(sup, rng),
                   fmt_amount(amt, rng.randrange(4)), note])
    wb.save(data / "订单明细.xlsx")

    # CSV：UTF-8 无 BOM 主文件 + GBK 副本（内容一致）
    header = ["交易时间", "对方户名", "金额", "摘要"]
    with open(data / "银行流水.csv", "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        for r in bank:
            w.writerow(r)
    # GBK 副本：¥(U+00A5) GBK 编不了，等价换成全角￥(U+FFE5，GBK 可编码）
    with open(data / "银行流水_gbk.csv", "w", encoding="gbk", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        for r in bank:
            w.writerow([c.replace("¥", "￥") if isinstance(c, str) else c
                        for c in r])

    # 供应商台账：规范名 + 别名 + 税号 + 开户行
    wb = Workbook()
    ws = wb.active
    ws.title = "供应商台账"
    ws.append(["名称", "别名", "税号", "开户行"])
    for tup in SUPPLIERS:
        ws.append([tup[0], "、".join(tup[1:]),
                   "91" + "".join(rng.choice("0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ")
                                 for _ in range(16)),
                   rng.choice(["柳州银行城中支行", "中国工商银行柳州分行",
                               "中国建设银行南宁分行", "农业银行桂林支行"])])
    wb.save(data / "供应商台账.xlsx")

    # ---------- ground_truth.json（构造计数，绝不手改） ----------
    gt = {
        "orders_total": 300,
        "orders_illegal_date": len(ILLEGAL_DATES),      # 5
        "orders_duplicate": 10,
        "orders_cleaned": 285,                          # 300 − 5 − 10
        "bank_total": 260,
        "exact": n_exact,                               # 240
        "tolerance": n_fee,                             # 3
        "one_sided_total": n_one + 17,                   # 59
        "orders_only": n_one,                           # 42
        "bank_only": 17,
        "fee_diff_pct": 0.63,
    }
    (ROOT / "ground_truth.json").write_text(
        json.dumps(gt, ensure_ascii=False, indent=2), encoding="utf-8")
    print("数据已生成 → data\（订单300/流水260/供应商40）ground_truth.json")
    print("对账真值: 精确=%d 容差=%d 单边=%d（订单单边%d+流水单边%d）"
          % (gt["exact"], gt["tolerance"], gt["one_sided_total"],
             gt["orders_only"], gt["bank_only"]))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default="data")
    build()
