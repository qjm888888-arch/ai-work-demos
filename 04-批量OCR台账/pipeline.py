# -*- coding: utf-8 -*-
"""pipeline.py — CLI：批量单据图片 → OCR → 抽取 → 校验 → Excel 台账 + 异常清单

    python pipeline.py --input samples --out out

产物：
  out/台账.xlsx      正常单据（表头加粗、冻结首行、自动筛选）
  out/异常清单.xlsx  异常单据（含原因列）
  out/run.log       每张图的耗时 / 置信度 / 抽取结果 / 判定
"""
import argparse
import datetime as dt
import pathlib
import time

from extract import LABELS, _split_label_value, extract_fields
from ocr import OcrRunner
from validate import run_validation


def _raw_id(rows):
    """编号的 OCR 原文（未做 BX 规则还原），用于审计披露。"""
    pending = False
    for row in rows:
        label, value = _split_label_value((row["text"] or "").strip())
        if label == "单据编号":
            if value:
                return value
            pending = True
            continue
        if pending:
            return row["text"].strip() or None
        pending = False
    return None

LEDGER_HEADERS = ["单据编号", "日期", "受票单位", "金额", "用途"]
ANOMALY_HEADERS = LEDGER_HEADERS + ["异常原因"]


def run(input_dir, out_dir):
    input_dir = pathlib.Path(input_dir)
    out_dir = pathlib.Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    images = sorted(input_dir.glob("sample_*.png"))
    if not images:
        raise SystemExit("没有找到 sample_*.png，请先跑 make_samples.py")

    runner = OcrRunner()
    records = []
    log_lines = []
    for img in images:
        t0 = time.time()
        rows = runner.recognize(str(img))
        elapsed = time.time() - t0
        f = extract_fields(rows)
        conf = runner.average_conf(rows)
        records.append({"file": img.name, "fields": f, "avg_conf": conf,
                         "raw_id": _raw_id(rows)})
        amount = "%.2f" % f["金额"] if f["金额"] is not None else "-"
        log_lines.append(
            "[%s] 耗时%.2fs 置信度%.3f 编号=%s 日期=%s 金额=%s 判定=%s" % (
                img.name, elapsed, conf,
                f["单据编号"] or "-", f["日期"] or "-", amount,
                "候选"))
        print("  %s %.2fs conf=%.3f" % (img.name, elapsed, conf))

    ledger, anomalies = run_validation(records)

    # 日志判认定稿
    by_file = {r["file"]: r for r in ledger + anomalies}
    for line in log_lines:
        name = line.split("]")[0][1:]
        rec = by_file.get(name)
        verdict = "入台账" if rec in ledger else \
            "异常:" + ",".join(rec["reasons"])
        log_lines[log_lines.index(line)] = line.replace("判定=候选",
                                                        "判定=" + verdict)

    (out_dir / "run.log").write_text(
        "\n".join(
            ["# 批量OCR台账运行日志 " + dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S")] +
            log_lines),
        encoding="utf-8")

    _write_xlsx(out_dir / "台账.xlsx", LEDGER_HEADERS,
                [[r["fields"][h] for h in LEDGER_HEADERS] for r in ledger])
    _write_xlsx(out_dir / "异常清单.xlsx", ANOMALY_HEADERS,
                [[r["fields"][h] for h in LEDGER_HEADERS] +
                 [",".join(r["reasons"])] for r in anomalies])

    print("台账 %d 条，异常 %d 条 → %s" % (len(ledger), len(anomalies), out_dir))
    return ledger, anomalies


def _write_xlsx(path, headers, rows):
    from openpyxl import Workbook
    from openpyxl.styles import Font, Alignment
    wb = Workbook()
    ws = wb.active
    ws.title = path.stem
    ws.append(headers)
    for c in ws[1]:
        c.font = Font(bold=True)
        c.alignment = Alignment(horizontal="center")
    for row in rows:
        ws.append(row)
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = "A1:%s%d" % (
        chr(ord("A") + len(headers) - 1), max(len(rows), 1) + 1)
    wb.save(path)


def main():
    ap = argparse.ArgumentParser(description="批量单据 OCR 台账流水线")
    ap.add_argument("--input", default="samples", help="单据图片目录")
    ap.add_argument("--out", default="out", help="产物目录")
    args = ap.parse_args()
    run(args.input, args.out)


if __name__ == "__main__":
    main()
