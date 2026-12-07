# -*- coding: utf-8 -*-
"""make_mock.py — 06 产物不在时的兜底假数据（同结构 xlsx，供演示）。

    python make_mock.py --out _mock_src

生成四个与 06 out 同名同结构的文件：订单_clean.xlsx / 流水_clean.xlsx /
对账结果.xlsx（精确/容差/单边账三个 sheet）/ 异常清单.xlsx。
全部虚构，仅用于 06 目录缺失时的看板演示兜底（README 写明）。
"""
import argparse
import pathlib
import random
from decimal import Decimal, ROUND_HALF_UP

import openpyxl


def quant(v):
    return (Decimal(v) / 100).quantize(Decimal("0.01"), ROUND_HALF_UP)


def build(out_dir):
    rng = random.Random(20261207)
    out = pathlib.Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)

    n_exact, n_fee, n_orders_only, n_bank_only = 40, 3, 8, 5
    suppliers = ["柳州鑫达建材有限公司", "南宁宏图机械有限公司", "桂林顺发贸易有限公司"]
    exact_rows = []
    for i in range(n_exact):
        amt = quant(rng.randrange(50, 50000))
        exact_rows.append(["ORD%04d" % (i + 1), "2026-11-%02d" % (1 + i % 28),
                            suppliers[i % 3], amt])
    tol_rows = []
    for k in range(n_fee):
        amt = quant(rng.randrange(50, 50000))
        tol_rows.append(["ORDF%03d" % (k + 1), "2026-11-%02d" % (10 + k),
                          suppliers[k % 3], amt,
                          quant(amt * Decimal("1.0063"))])
    o_only = []
    for j in range(n_orders_only):
        o_only.append(["ORDX%03d" % (j + 1), "2026-11-%02d" % (1 + j),
                        suppliers[j % 3], quant(rng.randrange(50, 50000))])
    b_only = []
    for j in range(n_bank_only):
        b_only.append(["仅流水", "2026-11-%02d" % (20 + j),
                        suppliers[j % 3], quant(rng.randrange(50, 50000))])

    # 订单_clean.xlsx（exactly matched + tolerance + order-only）
    orders = exact_rows + [[r[0], r[1], r[2], r[3]] for r in tol_rows] + o_only
    rng.shuffle(orders)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "订单清洗后"
    ws.append(["订单号", "日期", "供应商", "金额", "备注"])
    for no, d, s, a in orders:
        ws.append([no, d, s, str(a), "框架内"])
    wb.save(out / "订单_clean.xlsx")

    # 流水_clean.xlsx
    bank = []
    for r in exact_rows:
        bank.append([r[1], r[2], str(r[3]), "货款"])
    for r in tol_rows:
        bank.append([r[1], r[2], str(r[4]), "手续费"])
    for r in b_only:
        bank.append([r[1], r[2], str(r[3]), "往来款"])
    rng.shuffle(bank)
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "流水清洗后"
    ws.append(["日期", "户名", "金额", "摘要"])
    for d, n, a, s in bank:
        ws.append([d, n, a, s])
    wb.save(out / "流水_clean.xlsx")

    # 对账结果.xlsx（三 sheet）
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "精确匹配"
    ws.append(["订单号", "日期", "供应商", "订单金额", "流水金额", "摘要"])
    for no, d, s, a in exact_rows:
        ws.append([no, d, s, str(a), str(a), "货款"])
    ws = wb.create_sheet("容差匹配")
    ws.append(["订单号", "日期", "供应商", "订单金额", "流水金额", "相对差%"])
    for no, d, s, a, b in tol_rows:
        ws.append([no, d, s, str(a), str(b), 0.63])
    ws = wb.create_sheet("单边账")
    ws.append(["方向", "订单号", "日期", "供应商(订单)/户名(流水)", "金额"])
    for no, d, s, a in o_only:
        ws.append(["仅订单", no, d, s, str(a)])
    for tag, d, n, a in b_only:
        ws.append(["仅流水", "", d, n, str(a)])
    wb.save(out / "对账结果.xlsx")

    # 异常清单.xlsx（非法日期 + 重复）
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "清洗异常"
    ws.append(["类型", "原因", "原始数据"])
    ws.append(["非法日期", "2026-02-30 不存在", '{"订单号": "ORDX001", "日期": "2026-02-30"}'])
    ws.append(["重复行", "业务键重复（订单号+日期+金额）", '{"订单号": "ORD0001"}'])
    wb.save(out / "异常清单.xlsx")

    print("mock 数据 → %s（订单%d / 流水%d / 异常2）" % (out, len(orders), len(bank)))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="_mock_src")
    build(ap.parse_args().out)
