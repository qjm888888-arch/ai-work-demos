# -*- coding: utf-8 -*-
"""test_reconcile.py — 自测：临时目录跑两遍，全绿才算完成。

硬指标（任务书）：
  1. 300 行订单 → 清洗后 285（300 − 5 非法日期 − 10 重复），写死断言
  2. 金额全部 Decimal 两位小数（0.1+0.2 式校验，不允许 float 误差）
  3. 对账三数与 ground_truth.json 完全一致
  4. 幂等：连跑两次输出一致
  5. 测试用 tempfile.mkdtemp，不污染 out\\
  6. CSV 编码回退链可读（utf-8-sig → gbk）
"""
import csv
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile

from reconcile import read_bank, run
from clean import parse_amount, parse_date

ROOT = pathlib.Path(__file__).resolve().parent
PASSED = 0

try:                                   # GBK 终端打不出 ¥，stdout 改 UTF-8
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


def check(cond, msg):
    global PASSED
    if not cond:
        print("FAIL:", msg)
        sys.exit(1)
    PASSED += 1
    print("  PASS:", msg)


def main():
    gt = json.loads((ROOT / "ground_truth.json").read_text(encoding="utf-8"))

    # ---------- 单元：清洗函数 ----------
    check(parse_amount("¥1,234.56") == parse_amount("1234.56"),
          "金额 ¥1,234.56 == 1234.56")
    check(parse_amount("(1,234.56)") == parse_amount("-1234.56"),
          "括号负数 (1,234.56) == -1234.56")
    check(parse_amount("１２３４.５６") == parse_amount("1234.56"),
          "全角金额 １２３４.５６ == 1234.56")
    check(parse_amount("3,000") == parse_amount("3000.00"),
          "金额统一两位小数")
    check(parse_date("2026-11-03").isoformat() == "2026-11-03", "ISO 日期")
    check(parse_date("2026/11/3").isoformat() == "2026-11-03", "斜杠日期")
    check(parse_date("2026年11月3日").isoformat() == "2026-11-03",
          "中文日期")
    # 日-月-年：11 月 3 日写作 03-11-2026
    check(parse_date("03-11-2026").isoformat() == "2026-11-03",
          "日-月-年日期（03-11-2026 = 2026-11-03）")
    check(parse_date("2026-02-30") is None, "非法日期 2026-02-30 → None")
    check(parse_date("2026-13-01") is None, "非法月份 2026-13-01 → None")

    # Decimal 无 float 误差（主Bot 坑1）
    d = parse_amount("0.1") + parse_amount("0.2")
    check(d == parse_amount("0.3"), "0.1 + 0.2 == 0.3（Decimal，无 float 误差）")
    check(parse_amount("1.005").quantize(__import__("decimal").Decimal("0.01"))
          == parse_amount("1.01"), "金额 quantize 到分")
    # 所有金额返回值必须是 Decimal（不是 float）
    check(isinstance(parse_amount("123.45"), __import__("decimal").Decimal),
          "parse_amount 返回 Decimal 而非 float")

    # ---------- 端到端：临时目录连跑两遍 ----------
    data_dir = ROOT / "data"
    outs = []
    for k in range(2):
        out = pathlib.Path(tempfile.mkdtemp(prefix="recon_test_%d_" % k))
        r = run(str(data_dir), str(out))
        outs.append(out)
        check(r["订单保留"] == gt["orders_cleaned"] == 285,
              "第 %d 遍：清洗后订单 %d 行（写死 285 = 300−5−10）" % (k + 1, r["订单保留"]))
        check(r["非法日期"] == gt["orders_illegal_date"],
              "第 %d 遍：非法日期 %d 行" % (k + 1, r["非法日期"]))
        check(r["重复"] == gt["orders_duplicate"],
              "第 %d 遍：重复 %d 行" % (k + 1, r["重复"]))
        check(r["流水保留"] == gt["bank_total"],
              "第 %d 遍：流水保留 %d 行" % (k + 1, r["流水保留"]))
        # 对账三数与 ground_truth 完全一致
        check(r["精确"] == gt["exact"],
              "第 %d 遍：精确匹配 %d（ground_truth=%d）" % (k + 1, r["精确"], gt["exact"]))
        check(r["容差"] == gt["tolerance"],
              "第 %d 遍：容差匹配 %d（ground_truth=%d）" % (k + 1, r["容差"], gt["tolerance"]))
        one_sided = r["订单单边"] + r["流水单边"]
        check(one_sided == gt["one_sided_total"],
              "第 %d 遍：单边账合计 %d（订单 %d + 流水 %d，ground_truth=%d）"
              % (k + 1, one_sided, r["订单单边"], r["流水单边"],
                 gt["one_sided_total"]))
        check(r["订单单边"] == gt["orders_only"] and
              r["流水单边"] == gt["bank_only"],
              "第 %d 遍：单边方向分账正确（订单 %d / 流水 %d）"
              % (k + 1, r["订单单边"], r["流水单边"]))
        check((out / "订单_clean.xlsx").exists() and
              (out / "流水_clean.xlsx").exists() and
              (out / "对账结果.xlsx").exists() and
              (out / "异常清单.xlsx").exists(),
              "第 %d 遍：4 个产物齐全" % (k + 1))
        # 交付目录干净：只有 4 xlsx + run.log
        names = sorted(p.name for p in out.iterdir())
        check(names == ["run.log", "对账结果.xlsx", "异常清单.xlsx",
                        "流水_clean.xlsx", "订单_clean.xlsx"],
              "第 %d 遍：out 目录仅 4 xlsx + run.log（实际 %s）" % (k + 1, names))

    # ---------- 幂等：两遍输出文本级一致 ----------
    import openpyxl
    for f in ["订单_clean.xlsx", "流水_clean.xlsx", "对账结果.xlsx",
              "异常清单.xlsx"]:
        def dump(p):
            wb = openpyxl.load_workbook(p, read_only=True)
            d = {}
            for ws in wb:
                d[ws.title] = [
                    [("" if c is None else str(c)) for c in row]
                    for row in ws.iter_rows(values_only=True)]
            wb.close()
            return d
        a, b = dump(outs[0] / f), dump(outs[1] / f)
        check(a == b, "幂等：%s 两遍输出逐格一致" % f)

    # ---------- CSV 编码回退链 ----------
    rows, enc = read_bank(data_dir)
    check(enc in ("utf-8-sig", "gbk"), "主 CSV 可读（编码 %s）" % enc)
    check(len(rows) == gt["bank_total"], "流水 CSV %d 行" % len(rows))
    with open(data_dir / "银行流水_gbk.csv", encoding="gbk", newline="") as f:
        gbk_rows = list(csv.DictReader(f))
    check(len(gbk_rows) == len(rows), "GBK 副本与主文件同 %d 行" % len(rows))

    for d in outs:
        shutil.rmtree(d, ignore_errors=True)

    print("\n全部通过：%d 项（清洗函数 13 · 两遍端到端 · 幂等逐格一致 · "
          "CSV 双编码）" % PASSED)
    print("对账三数：精确=%d 容差=%d 单边=%d"
          % (gt["exact"], gt["tolerance"], gt["one_sided_total"]))


if __name__ == "__main__":
    main()
