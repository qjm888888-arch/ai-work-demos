# -*- coding: utf-8 -*-
"""dashboard.py — CLI：读 06 对账产物 → 重算 KPI → 生成单文件 dashboard.html。

    python dashboard.py --src ..\\06-Excel清洗对账\\out --out out
    python dashboard.py --src ../_empty --out out/test --mock-fail   # 空数据降级自测

口径（README 同步，主Bot 经验2：KPI 可追溯，按源表重算）：
  1. 订单总额      = 订单_clean.xlsx 金额合计（Decimal）
  2. 已对账金额    = 精确匹配 240 笔订单金额 + 容差匹配 3 笔订单金额
  3. 对账率        = (精确笔数 + 容差笔数) / 订单保留笔数（笔数口径）
  4. 异常笔数      = 异常清单.xlsx 行数（非法日期 + 重复）
  5. 单边账金额    = 对账结果.xlsx 单边账 sheet 金额合计（仅订单+仅流水）

只读 06 产物，不改 06。写文件原子替换（tmp + os.replace）。
"""
import argparse
import datetime as dt
import json
import pathlib
import sys
from decimal import Decimal

import openpyxl

ROOT = pathlib.Path(__file__).resolve().parent


def _read_sheet(path, sheet=None):
    """读 xlsx 单表 → (header, rows)。单元格金额列是两位小数字符串。"""
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    ws = wb[sheet] if sheet else wb.active
    rows = list(ws.iter_rows(values_only=True))
    wb.close()
    if not rows:
        return [], []
    header = [str(h).strip() for h in rows[0]]
    out = []
    for r in rows[1:]:
        if not any(r):
            continue
        out.append(dict(zip(header, ["" if v is None else v for v in r])))
    return header, out


def _dec(v):
    """字符串/Decimal → Decimal（两位小数字面值为安全输入）。"""
    if v is None or v == "":
        return None
    if isinstance(v, Decimal):
        return v
    return Decimal(str(v))


def load_source(src):
    """读 06 的四个产物 → 统一行集。src 不存在 → raise FileNotFoundError。"""
    src = pathlib.Path(src)
    need = ["订单_clean.xlsx", "流水_clean.xlsx", "对账结果.xlsx", "异常清单.xlsx"]
    for n in need:
        if not (src / n).exists():
            raise FileNotFoundError("缺文件: %s" % (src / n))

    _, orders = _read_sheet(src / "订单_clean.xlsx")
    _, bank = _read_sheet(src / "流水_clean.xlsx")
    _, exc = _read_sheet(src / "异常清单.xlsx")

    # 对账结果三个 sheet 拼成明细行集
    detail = []
    for sheet, status in (("精确匹配", "精确匹配"), ("容差匹配", "容差匹配"),
                          ("单边账", "单边")):
        _, rows = _read_sheet(src / "对账结果.xlsx", sheet)
        for r in rows:
            row = dict(r)
            row["对账状态"] = status
            if status == "单边":
                row["订单金额"] = row.get("订单金额") or ""
                row["流水金额"] = row.get("流水金额") or ""
                row["订单号"] = row.get("订单号") or ""
                row["供应商"] = row.get("供应商") or row.get("供应商(订单)/户名(流水)") or ""
            detail.append(row)
    return {"orders": orders, "bank": bank, "exceptions": exc, "detail": detail}


def compute(src_dir):
    """按源表重算 KPI + 图表数据（Decimal 到分，禁止估算）。"""
    src = load_source(src_dir)

    orders_total = sum((_dec(r["金额"]) for r in src["orders"]), Decimal("0"))
    exc_count = len(src["exceptions"])

    exact_rows = [r for r in src["detail"] if r["对账状态"] == "精确匹配"]
    tol_rows = [r for r in src["detail"] if r["对账状态"] == "容差匹配"]
    one_rows = [r for r in src["detail"] if r["对账状态"] == "单边"]

    matched_amt = sum((_dec(r["订单金额"]) for r in exact_rows), Decimal("0")) \
        + sum((_dec(r["订单金额"]) for r in tol_rows), Decimal("0"))
    one_amt = sum((_dec(r["金额"]) for r in one_rows), Decimal("0"))
    n_orders = len(src["orders"])
    n_matched = len(exact_rows) + len(tol_rows)
    rate = (Decimal(n_matched) / Decimal(n_orders) * 100) if n_orders else Decimal("0")

    # 趋势：按日订单金额（保留日期顺序）
    trend = sorted(src["orders"], key=lambda r: r["日期"])
    trend_map = {}
    for r in trend:
        d = str(r["日期"])[:10]
        trend_map[d] = trend_map.get(d, Decimal("0")) + _dec(r["金额"])
    trend_rows = [{"日期": d, "金额": str(amt)} for d, amt in trend_map.items()]

    # 供应商 Top10（按订单金额合计）
    sup_map = {}
    for r in src["orders"]:
        s = str(r["供应商"] or "")
        sup_map[s] = sup_map.get(s, Decimal("0")) + _dec(r["金额"])
    sup_rows = sorted(sup_map.items(), key=lambda kv: kv[1], reverse=True)[:10]
    sup_rows = [{"供应商": s, "金额": str(a)} for s, a in sup_rows]

    # 对账结构笔数
    struct = {"精确": len(exact_rows), "容差": len(tol_rows),
              "单边-仅订单": len([r for r in one_rows if str(r.get("方向", "")) == "仅订单"]),
              "单边-仅流水": len([r for r in one_rows if str(r.get("方向", "")) == "仅流水"])}

    kpi = {
        "订单总额": str(orders_total),
        "已对账金额": str(matched_amt),
        "对账率": "%.1f%%" % rate,
        "对账率_raw": "%.4f" % rate,
        "异常笔数": exc_count,
        "单边账金额": str(one_amt),
        "订单笔数": n_orders,
        "已对账笔数": n_matched,
        "精确笔数": len(exact_rows),
        "容差笔数": len(tol_rows),
        "单边笔数": len(one_rows),
    }
    # 明细表（金额 str 到分，供表格与筛选）
    table = []
    for r in src["detail"]:
        table.append({
            "对账状态": r["对账状态"],
            "方向": r.get("方向", ""),
            "订单号": str(r.get("订单号", "") or ""),
            "日期": str(r.get("日期", "") or "")[:10],
            "供应商": str(r.get("供应商", "") or ""),
            "订单金额": str(_dec(r.get("订单金额")) or ""),
            "流水金额": str(_dec(r.get("流水金额")) or ""),
            "摘要": str(r.get("摘要", "") or ""),
        })
    table.sort(key=lambda x: (x["对账状态"] != "精确匹配", x["日期"], x["订单号"]))
    return {"kpi": kpi, "detail": table, "trend": trend_rows,
            "suppliers": sup_rows, "structure": struct,
            "src_names": {"订单": "订单_clean.xlsx", "流水": "流水_clean.xlsx",
                          "对账结果": "对账结果.xlsx（三个 sheet）", "异常": "异常清单.xlsx"}}


def run(src, out_dir, now=None):
    src, out_dir = pathlib.Path(src), pathlib.Path(out_dir)
    if now is None:
        now = dt.datetime.now()
    data = compute(src)
    from render import render_html
    html = render_html(data, now)
    out_dir.mkdir(parents=True, exist_ok=True)
    html_path = out_dir / "dashboard.html"
    tmp = html_path.with_name(html_path.name + ".tmp")
    tmp.write_text(html, encoding="utf-8")
    tmp.replace(html_path)

    log_lines = [
        "# 数据看板 %s" % now.strftime("%Y-%m-%d %H:%M:%S"),
        "# 数据源（只读）: %s" % src,
        "# KPI 重算: 订单总额=%s 已对账金额=%s 对账率=%s 异常笔数=%d 单边账金额=%s"
        % (data["kpi"]["订单总额"], data["kpi"]["已对账金额"],
           data["kpi"]["对账率"], data["kpi"]["异常笔数"], data["kpi"]["单边账金额"]),
        "# 明细行数=%d（精确%d 容差%d 单边%d）"
        % (len(data["detail"]), data["kpi"]["精确笔数"], data["kpi"]["容差笔数"],
           data["kpi"]["单边笔数"]),
    ]
    (out_dir / "run.log").write_text("\n".join(log_lines), encoding="utf-8")
    return html_path, log_lines


def main():
    ap = argparse.ArgumentParser(description="生成 07 数据看板 HTML")
    ap.add_argument("--src", default=str(ROOT.parent / "06-Excel清洗对账" / "out"),
                    help="06 产物目录（只读）")
    ap.add_argument("--out", default="out", help="输出目录")
    args = ap.parse_args()
    html_path, _ = run(args.src, args.out)
    print("dashboard.html → %s（%d bytes）" % (html_path, html_path.stat().st_size))


if __name__ == "__main__":
    main()
