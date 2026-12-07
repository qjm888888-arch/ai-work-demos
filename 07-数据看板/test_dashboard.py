# -*- coding: utf-8 -*-
"""test_dashboard.py — 硬指标自测（全绿才算完成）。GBK 控制台也安全。"""
import io
import pathlib
import re
import sys
import tempfile

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))

from dashboard import compute, run, load_source  # noqa: E402
from render import render_html  # noqa: E402

import datetime as dt  # noqa: E402
from decimal import Decimal  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent
REAL_SRC = ROOT.parent / "06-Excel清洗对账" / "out"

passed = failed = 0
failures = []


def check(name, cond, detail=""):
    global passed, failed
    if cond:
        passed += 1
        print("  PASS %s" % name)
    else:
        failed += 1
        failures.append("%s %s" % (name, detail))
        print("  FAIL %s %s" % (name, detail))


def make_empty_dir():
    """真空表（只有表头，无数据行）——「空数据」用例。"""
    import openpyxl
    d = tempfile.mkdtemp()
    heads = {
        "订单_clean.xlsx": ("订单清洗后", ["订单号", "日期", "供应商", "金额", "备注"]),
        "流水_clean.xlsx": ("流水清洗后", ["日期", "户名", "金额", "摘要"]),
        "对账结果.xlsx": (None, None),   # 三 sheet 单独造
        "异常清单.xlsx": ("清洗异常", ["类型", "原因", "原始数据"]),
    }
    for n, (title, head) in heads.items():
        wb = openpyxl.Workbook()
        if n == "对账结果.xlsx":
            for i, (t, h) in enumerate([
                    ("精确匹配", ["订单号", "日期", "供应商", "订单金额", "流水金额", "摘要"]),
                    ("容差匹配", ["订单号", "日期", "供应商", "订单金额", "流水金额", "相对差%"]),
                    ("单边账", ["方向", "订单号", "日期", "供应商(订单)/户名(流水)", "金额"])]):
                ws = wb.active if i == 0 else wb.create_sheet()
                ws.title = t
                ws.append(h)
        else:
            ws = wb.active
            ws.title = title
            ws.append(head)
        wb.save(pathlib.Path(d) / n)
    return pathlib.Path(d)


def read_all_sheets(path):
    """读 xlsx 全部 sheet → {sheet: rows}（用于重算断言）。"""
    import openpyxl
    wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
    out = {}
    for name in wb.sheetnames:
        rows = list(wb[name].iter_rows(values_only=True))
        header = [str(h).strip() for h in rows[0]] if rows else []
        out[name] = [dict(zip(header, ["" if v is None else v for v in r]))
                     for r in rows[1:] if any(r)]
    wb.close()
    return out


def kpi_from_html(html):
    """从 HTML 内联 JSON 里取 dashboard 页面上报的 KPI 字典。"""
    m = re.search(r"var DATA = (\{.*?\});\nvar tbody", html, re.S)
    import json
    return json.loads(m.group(1))["kpi"]


print("== 1. 真实 06 数据上跑 dashboard ==")
html_path, _ = run(REAL_SRC, tempfile.mkdtemp())
html = html_path.read_text(encoding="utf-8")
kpi = kpi_from_html(html)
check("KPI 五数存在", all(k in kpi for k in
      ["订单总额", "已对账金额", "对账率", "异常笔数", "单边账金额"]))

# 按源表重算（独立实现，不复用 dashboard.compute）
all_sheets = read_all_sheets(REAL_SRC / "对账结果.xlsx")
exc_wb = read_all_sheets(REAL_SRC / "异常清单.xlsx")
orders_wb = {k: v for k, v in read_all_sheets(REAL_SRC / "订单_clean.xlsx").items()}
orders = list(orders_wb.values())[0]

exp_orders_total = sum(Decimal(r["金额"]) for r in orders)
exp_matched = sum(Decimal(r["订单金额"]) for r in all_sheets["精确匹配"]) \
    + sum(Decimal(r["订单金额"]) for r in all_sheets["容差匹配"])
exp_exc = sum(len(v) for v in exc_wb.values())
exp_one = sum(Decimal(r["金额"]) for r in all_sheets["单边账"])
n_o, n_m = len(orders), len(all_sheets["精确匹配"]) + len(all_sheets["容差匹配"])
exp_rate = n_m / n_o * 100 if n_o else 0

check("订单总额=源表重算", Decimal(kpi["订单总额"]) == exp_orders_total,
      "html=%s 重算=%s" % (kpi["订单总额"], exp_orders_total))
check("已对账金额=源表重算", Decimal(kpi["已对账金额"]) == exp_matched,
      "html=%s 重算=%s" % (kpi["已对账金额"], exp_matched))
check("对账率=源表重算", abs(Decimal(kpi["对账率"].rstrip("%")) - Decimal(str(exp_rate))) < Decimal("0.05"),
      "html=%s 重算=%%.1f%%" % kpi["对账率"])
check("异常笔数=源表重算", int(kpi["异常笔数"]) == exp_exc,
      "html=%s 重算=%d" % (kpi["异常笔数"], exp_exc))
check("单边账金额=源表重算", Decimal(kpi["单边账金额"]) == exp_one,
      "html=%s 重算=%s" % (kpi["单边账金额"], exp_one))

print("== 2. 无外部资源引用 ==")
urls = re.findall(r'https?://', html)
check("无 http(s) 外链（内联 data: 除外）", not urls, str(urls[:5]))

print("== 3. 明细表行数 ==")
data = compute(REAL_SRC)
n_detail = len(data["detail"])
n_sheets = (len(all_sheets["精确匹配"]) + len(all_sheets["容差匹配"])
            + len(all_sheets["单边账"]))
check("明细行数=对账结果三 sheet 合计", n_detail == n_sheets,
      "%d vs %d" % (n_detail, n_sheets))
one_rows = [r for r in data["detail"] if r["对账状态"] == "单边"]
check("筛选'单边'行数=单边账笔数", len(one_rows) == len(all_sheets["单边账"]),
      "%d vs %d" % (len(one_rows), len(all_sheets["单边账"])))

print("== 4. 空数据降级 ==")
empty = make_empty_dir()
data_empty = compute(empty)
html_empty = render_html(data_empty, dt.datetime(2000, 1, 1))
check("空数据页面含「暂无数据」", "暂无数据" in html_empty)
check("空数据页面无 NaN", "NaN" not in html_empty and "NaN" not in html_empty.lower())

print("== 5. 文件大小 ==")
check("HTML < 2MB", html_path.stat().st_size < 2 * 1024 * 1024,
      "%d bytes" % html_path.stat().st_size)

print("== 6. 幂等 ==")
h1, _ = run(REAL_SRC, tempfile.mkdtemp())
h2, _ = run(REAL_SRC, tempfile.mkdtemp())
t1 = h1.read_text(encoding="utf-8")
t2 = h2.read_text(encoding="utf-8")
# 生成时间戳是唯一允许差异；其余逐字节一致
tmask = lambda t: re.sub(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}", "T", t)
check("连跑两次一致（除时间戳）", tmask(t1) == tmask(t2),
      "first differ at %d" %
      next((i for i, (a, b) in enumerate(zip(tmask(t1), tmask(t2))) if a != b), -1))

print("== 7. make_mock 兜底可跑 ==")
import subprocess
mp = subprocess.run([sys.executable, str(ROOT / "make_mock.py"),
                    "--out", tempfile.mkdtemp()],
                   capture_output=True, text=True, encoding="utf-8",
                   errors="replace", cwd=str(ROOT))
check("make_mock 正常生成", mp.returncode == 0, mp.stderr[:200])

print()
print("结果: %d 通过 / %d 失败" % (passed, failed))
if failed:
    for f in failures:
        print("  ✗", f)
sys.exit(1 if failed else 0)
