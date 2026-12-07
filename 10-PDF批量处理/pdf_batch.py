# -*- coding: utf-8 -*-
"""pdf_batch.py — 批量 PDF 处理 CLI（任务 10）。

用法：
  python pdf_batch.py --in data --out out --op all
  python pdf_batch.py --in data --out out --op merge
  python pdf_batch.py --in data --out out --op split
  python pdf_batch.py --in data --out out --op watermark --text 演示水印
  python pdf_batch.py --in data --out out --op extract
  python pdf_batch.py --in data --out out --op encrypt --password-env PDF_PASSWORD

约定：只读源文件，输出一律写 out\；异常进 异常清单.csv，退出码仍为 0；
     encrypt 未设 PDF_PASSWORD 时退出码 2，不生成半成品。
"""
import argparse
import os
import sys
import time

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import ops  # noqa: E402

def _merge(d, o, t, p, log=None):
    return ops.merge(d, o, password=p, run_log=log)


def _split(d, o, t, p, log=None):
    return ops.split(d, o, password=p, run_log=log)


def _watermark(d, o, t, p, log=None):
    return ops.watermark(d, o, text=t, password=p, run_log=log)


def _extract(d, o, t, p, log=None):
    return ops.extract(d, o, password=p, run_log=log)


def _encrypt(d, o, t, p, log=None):
    return ops.encrypt(d, o, password=p, run_log=log)


OPS = {"merge": _merge, "split": _split, "watermark": _watermark,
       "extract": _extract, "encrypt": _encrypt}


def main():
    ap = argparse.ArgumentParser(description="批量 PDF 处理：合并/拆分/水印/抽文字/加密")
    ap.add_argument("--in", dest="indir", default="data", help="源目录")
    ap.add_argument("--out", dest="outdir", default="out", help="输出目录")
    ap.add_argument("--op", required=True,
                    choices=["merge", "split", "watermark", "extract", "encrypt", "all"])
    ap.add_argument("--text", default="演示水印", help="水印文字")
    ap.add_argument("--password-env", default="PDF_PASSWORD",
                    help="读取密码的环境变量名")
    args = ap.parse_args()

    data_dir = os.path.abspath(args.indir)
    out_dir = os.path.abspath(args.outdir)
    if not os.path.isdir(data_dir):
        print("源目录不存在：%s" % data_dir)
        return 1
    os.makedirs(out_dir, exist_ok=True)

    password = os.environ.get(args.password_env)  # 密码只从环境变量来
    ops_to_run = (["merge", "split", "watermark", "extract", "encrypt"]
                  if args.op == "all" else [args.op])

    if args.op == "encrypt" and password is None:
        print("错误：环境变量 %s 未设置，拒绝加密（不生成半成品）" % args.password_env)
        return 2  # encrypt 单独跑且未设密码：明确报错退出码 2

    run_log = open(os.path.join(out_dir, "run.log"), "a", encoding="utf-8")
    all_rows = []
    try:
        for op in ops_to_run:
            if op == "encrypt" and password is None:
                # --op all 但没设密码：跳过加密并记日志，不报错退出
                run_log.write("%s | encrypt | 跳过：%s 未设置\n"
                              % (time.strftime("%Y-%m-%d %H:%M:%S"), args.password_env))
                run_log.flush()
                continue
            t0 = time.monotonic()
            stats, rows = OPS[op](data_dir, out_dir, args.text,
                                  password, run_log)
            all_rows.extend(rows)
            elapsed = time.monotonic() - t0
            total = sum(stats.values())
            # 失败数只算本 op 自己记的行（操作列=op）；探测阶段的坏文件行
            # 不属于任何 op，不混进该 op 的成功/失败计数（否则 encrypt 成功 5 却记 4）
            fail_n = sum(1 for r in rows if r[1] == op)
            ok_n = max(total - fail_n, 0)
            _log(run_log, op, total, ok_n, fail_n, elapsed)
            print("%s -> %s" % (op, stats))
    finally:
        run_log.close()

    seen = set()
    uniq = []
    for r in all_rows:
        key = tuple(r)
        if key not in seen:
            seen.add(key)
            uniq.append(r)
    exc_path = ops.write_exceptions(out_dir, uniq)
    print("异常清单：%s（%d 条）" % (exc_path, len(uniq)))
    return 0


def _log(run_log, op, total, ok, fail, elapsed):
    run_log.write("%s | %s | 处理 %d | 成功 %d | 失败 %d | %.2fs\n"
                  % (time.strftime("%Y-%m-%d %H:%M:%S"), op, total, ok, fail, elapsed))
    run_log.flush()


if __name__ == "__main__":
    sys.exit(main())
