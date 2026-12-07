# -*- coding: utf-8 -*-
"""reconcile.py — CLI：多来源脏表清洗 + 两表对账（订单 vs 流水）。

    python reconcile.py --data data --out out --clean
    python reconcile.py --data data --out out --clean --fee-tolerance 0.007

流程：读三份脏数据 → 清洗（日期/金额/名称/去重）→ 两轮对账
（精确 → 容差）→ 输出 4 个文件（原子替换：tmp + os.replace）。

对账轮次（主Bot 坑6：先精确、后容差、最后人工表；容差参数化）：
  第一轮 精确匹配：金额两位小数值相等 + 日期同天 + 供应商（归一后）一致
  第二轮 容差匹配：金额相对差 ≤ --fee-tolerance（默认 0.7%，覆盖 0.63% 手续费档）
  其余        单边账：仅订单 / 仅流水
"""
import argparse
import csv
import datetime as dt
import json
import pathlib
import sys
from decimal import Decimal

import openpyxl

from clean import (clean_bank, clean_orders, load_alias_map,
                   parse_amount, parse_date)

ROOT = pathlib.Path(__file__).resolve().parent


def read_orders(data_dir):
    """订单明细.xlsx → dict 行（中文路径 openpyxl 无碍）。"""
    wb = openpyxl.load_workbook(data_dir / "订单明细.xlsx",
                                read_only=True, data_only=True)
    ws = wb.active
    rows = list(ws.iter_rows(values_only=True))
    wb.close()
    header = [str(h).strip() for h in rows[0]]
    out = []
    for r in rows[1:]:
        if not any(r):
            continue
        out.append(dict(zip(header,
                            ["" if v is None else v for v in r])))
    return out


def read_bank(data_dir):
    """银行流水.csv：先 utf-8-sig，失败回退 gbk（主Bot 坑3）。

    返回 (rows, used_encoding)。
    """
    for enc in ("utf-8-sig", "gbk"):
        p = data_dir / "银行流水.csv"
        try:
            with open(p, encoding=enc, newline="") as f:
                return list(csv.DictReader(f)), enc
        except (UnicodeDecodeError, UnicodeError):
            continue
    # 主文件彻底读不了 → 试 GBK 副本
    p = data_dir / "银行流水_gbk.csv"
    if p.exists():
        with open(p, encoding="gbk", newline="") as f:
            return list(csv.DictReader(f)), "gbk(副本)"
    return [], None


def write_sheet(wb, title, header, rows, amount_cols):
    """写 sheet；金额列 Decimal → str 两位小数字符串（Excel 兼容）。

    首个 sheet 直接改 active 的标题（否则会留一个空的默认 Sheet）。
    """
    if wb.sheetnames == ["Sheet"] or wb.sheetnames == []:
        ws = wb.active
        ws.title = title
    else:
        ws = wb.create_sheet(title)
    ws.append(header)
    for r in rows:
        ws.append([_cell(r.get(k), k in amount_cols) for k in header])
    return ws


def _cell(v, is_amount):
    if is_amount:
        return None if v is None else str(v)          # Decimal 字面值
    if isinstance(v, (dt.date, dt.datetime)):
        return v.isoformat()
    return v


def _atomic_save(wb, path):
    """原子替换（主Bot 坑2）：先写 tmp，成功再 os.replace。"""
    tmp = path.with_name(path.name + ".tmp")
    try:
        wb.save(tmp)
        tmp.replace(path)
    finally:
        if tmp.exists():
            tmp.unlink()


def reconcile(orders_clean, bank_clean, tolerance):
    """两轮对账。tolerance 为 Decimal（如 Decimal('0.007')）。

    返回 dict：精确/容差/订单单边/流水单边 各表（金额保持 Decimal）。
    """
    exact, tol_matched = [], []
    orders_left = list(orders_clean)
    bank_left = list(bank_clean)

    # 第一轮：精确匹配（金额相等 + 日期同天 + 供应商一致），双重循环配对
    matched_o, matched_b = set(), set()
    for i, o in enumerate(orders_clean):
        for j, b in enumerate(bank_clean):
            if i in matched_o or j in matched_b:
                continue
            if (o["日期"] == b["日期"] and o["供应商"] == b["户名"]
                    and o["金额"] == b["金额"]):
                exact.append({"订单号": o["订单号"], "日期": o["日期"],
                              "供应商": o["供应商"], "订单金额": o["金额"],
                              "流水金额": b["金额"], "摘要": b["摘要"]})
                matched_o.add(i)
                matched_b.add(j)
                break

    # 第二轮：容差匹配（相对差 ≤ tolerance，按较大值为基准）
    for i, o in enumerate(orders_clean):
        if i in matched_o:
            continue
        for j, b in enumerate(bank_clean):
            if j in matched_b:
                continue
            if o["日期"] == b["日期"] and o["供应商"] == b["户名"]:
                base = max(abs(o["金额"]), abs(b["金额"]))
                if base == 0:
                    diff_ok = o["金额"] == b["金额"]
                else:
                    diff_ok = abs(o["金额"] - b["金额"]) / base <= tolerance
                if diff_ok:
                    tol_matched.append({"订单号": o["订单号"], "日期": o["日期"],
                                        "供应商": o["供应商"],
                                        "订单金额": o["金额"],
                                        "流水金额": b["金额"],
                                        "相对差%": float(
                                            abs(o["金额"] - b["金额"]) / base
                                            * 100)})
                    matched_o.add(i)
                    matched_b.add(j)
                    break

    orders_only = [o for i, o in enumerate(orders_clean)
                   if i not in matched_o]
    bank_only = [b for j, b in enumerate(bank_clean)
                 if j not in matched_b]
    return {"精确匹配": exact, "容差匹配": tol_matched,
            "订单单边": orders_only, "流水单边": bank_only}


def run(data_dir, out_dir, clean=True, fee_tolerance="0.007"):
    data_dir, out_dir = pathlib.Path(data_dir), pathlib.Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    log = []

    def say(msg):
        print(msg)
        log.append(msg)

    say("# Excel 清洗对账 %s" % dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"))
    say("# 输入: %s  容差: %s" % (data_dir, fee_tolerance))

    alias_map = load_alias_map(data_dir)
    say("别名表: %d 条（供应商台账）" % len(alias_map))

    orders_raw = read_orders(data_dir)
    bank_raw, enc = read_bank(data_dir)
    say("原始行数: 订单=%d 流水=%d（流水编码 %s）"
        % (len(orders_raw), len(bank_raw), enc))

    # 清洗
    orders_clean, illegal, duplicates = [], [], []
    if clean:
        orders_clean, illegal, duplicates = clean_orders(orders_raw,
                                                        alias_map)
        bank_clean, bank_failed = clean_bank(bank_raw, alias_map)
    else:
        orders_clean = orders_raw
        bank_clean = bank_raw
        illegal, duplicates, bank_failed = [], [], []
    say("清洗结果: 订单保留 %d（非法日期 %d / 重复 %d）；流水保留 %d（解析失败 %d）"
        % (len(orders_clean), len(illegal), len(duplicates),
           len(bank_clean), len(bank_failed)))

    # 对账
    res = reconcile(orders_clean, bank_clean,
                    Decimal(fee_tolerance))
    say("对账结果: 精确=%d 容差=%d 订单单边=%d 流水单边=%d" %
        (len(res["精确匹配"]), len(res["容差匹配"]),
         len(res["订单单边"]), len(res["流水单边"])))

    # 输出 4 文件（全部原子替换）
    # 注：write_sheet 自带首个 sheet 改名逻辑，run() 不再手工 rename——
    # 否则 sheetnames≠["Sheet"]，write_sheet 会另造第二个同名空 sheet，
    # 数据写进新 sheet 而 active（第一个）留空（2026-12-06 07 踩出）。
    wb = openpyxl.Workbook()
    write_sheet(wb, "订单清洗后",
                ["订单号", "日期", "供应商", "金额", "备注"],
                orders_clean, {"金额"})
    _atomic_save(wb, out_dir / "订单_clean.xlsx")

    wb = openpyxl.Workbook()
    write_sheet(wb, "流水清洗后",
                ["日期", "户名", "金额", "摘要"],
                bank_clean, {"金额"})
    _atomic_save(wb, out_dir / "流水_clean.xlsx")

    wb = openpyxl.Workbook()
    write_sheet(wb, "精确匹配",
                ["订单号", "日期", "供应商", "订单金额", "流水金额", "摘要"],
                res["精确匹配"], {"订单金额", "流水金额"})
    write_sheet(wb, "容差匹配",
                ["订单号", "日期", "供应商", "订单金额", "流水金额", "相对差%"],
                res["容差匹配"], {"订单金额", "流水金额"})
    write_sheet(wb, "单边账",
                ["方向", "订单号", "日期", "供应商(订单)/户名(流水)",
                 "金额"],
                [{"方向": "仅订单", "订单号": o["订单号"], "日期": o["日期"],
                  "供应商(订单)/户名(流水)": o["供应商"], "金额": o["金额"]}
                 for o in res["订单单边"]]
                + [{"方向": "仅流水", "订单号": "", "日期": b["日期"],
                    "供应商(订单)/户名(流水)": b["户名"], "金额": b["金额"]}
                   for b in res["流水单边"]],
                {"金额"})
    _atomic_save(wb, out_dir / "对账结果.xlsx")

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "清洗异常"
    ws.append(["类型", "原因", "原始数据"])
    for e in illegal:
        ws.append(["非法日期/金额", e["原因"],
                   json.dumps(e["原始行"], ensure_ascii=False)])
    for d in duplicates:
        ws.append(["重复行", "业务键重复（订单号+日期+金额）",
                   json.dumps(d["重复行"], ensure_ascii=False)])
    _atomic_save(wb, out_dir / "异常清单.xlsx")

    (out_dir / "run.log").write_text("\n".join(log), encoding="utf-8")
    return {"订单保留": len(orders_clean), "非法日期": len(illegal),
            "重复": len(duplicates), "流水保留": len(bank_clean),
            "精确": len(res["精确匹配"]), "容差": len(res["容差匹配"]),
            "订单单边": len(res["订单单边"]),
            "流水单边": len(res["流水单边"])}


def main():
    ap = argparse.ArgumentParser(description="Excel 批量清洗与对账")
    ap.add_argument("--data", default="data")
    ap.add_argument("--out", default="out")
    ap.add_argument("--clean", action="store_true", help="执行清洗（默认开）")
    ap.add_argument("--fee-tolerance", default="0.007",
                    help="容差匹配的相对差上限（默认 0.7%%）")
    args = ap.parse_args()
    run(args.data, args.out, clean=True, fee_tolerance=args.fee_tolerance)


if __name__ == "__main__":
    main()
