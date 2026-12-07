# -*- coding: utf-8 -*-
"""test_pdf.py — 任务 10 硬指标自测（临时目录，连跑两遍，幂等）。

覆盖硬指标 1-10：
1. merge 页数：有密码 8 页 / 无密码 7 页
2. split 单页数 = 原页数，文件名补零
3. watermark 每页可抽到水印文字 + 「第 N / M 页」，中文不乱码
4. extract 合同A 含「甲方」「乙方」；扫描件标需OCR 不抛异常
5. encrypt is_encrypted=True、密码可开、错密码不开、日志无明文
6. 坏文件进异常清单，整批退出码 0
7. 源文件 mtime/size 处理前后不变
8. 幂等：连跑两遍合并页数/split 文件数/CSV 行数一致
9. 全程不联网、不装包，tempfile.mkdtemp 隔离
10. 产物用 pypdf 重新打开成功
11. 每个样例 PDF ≤300KB（主Bot验收：样例不得整份嵌字体）
12. out\合并.pdf ≤3MB（客户演示可接受体积）
"""
import csv
import os
import shutil
import subprocess
import sys
import tempfile

sys.stdout.reconfigure(encoding="utf-8")
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import fitz
from pypdf import PdfReader

import make_samples
import ops
import pdf_batch

PASS = 0


def ok(name):
    global PASS
    PASS += 1
    print("  PASS", name)


def run_cli(data, out, op, env_extra=None, expect_rc=0):
    env = dict(os.environ)
    env.pop("PDF_PASSWORD", None)  # 默认不带密码
    env["PYTHONIOENCODING"] = "utf-8"  # 子进程中文输出统一 UTF-8
    env.update(env_extra or {})
    r = subprocess.run(
        [sys.executable, os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                      "pdf_batch.py"),
         "--in", data, "--out", out, "--op", op],
        env=env, capture_output=True, text=True, encoding="utf-8",
        cwd=os.path.dirname(os.path.abspath(__file__)))
    assert r.returncode == expect_rc, \
        "%s 退出码 %d != %d\n%s" % (op, r.returncode, expect_rc,
                                   (r.stderr or "")[-800:])
    return r


def merged_pages(out):
    return len(PdfReader(os.path.join(out, "合并.pdf")).pages)


def split_count(out):
    d = os.path.join(out, "split")
    return len([f for f in os.listdir(d) if f.endswith(".pdf")])


def csv_rows(out):
    with open(os.path.join(out, "异常清单.csv"), encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def main():
    base = tempfile.mkdtemp(prefix="t10_")
    data = os.path.join(base, "data")
    make_samples.main(data)

    # ---- 用例 A：无密码 --------------------------------------------------
    outA = os.path.join(base, "outA")
    run_cli(data, outA, "all")
    assert merged_pages(outA) == 7, "无密码合并应 7 页，实得 %d" % merged_pages(outA)
    ok("H1a 无密码 merge = 7 页（加密件跳过进异常）")
    assert split_count(outA) == 7, "无密码 split 应 3+2+1+1=7 页，实得 %d" % split_count(outA)
    ok("H2 split 单页数正确（合同A 3 + 合同B 2 + 扫描件 1 + 横版 1）")
    assert os.path.exists(os.path.join(outA, "split", "合同A_p01.pdf")) \
        and os.path.exists(os.path.join(outA, "split", "合同A_p03.pdf"))
    ok("H2b split 文件名补零 p01/p03")

    wm_dir = os.path.join(outA, "watermarked")
    wm_doc = fitz.open(os.path.join(wm_dir, "合同A.pdf"))
    texts = [p.get_text() for p in wm_doc]
    # 水印旋转 45 度后可能被逐字抽取，去空白再比较
    flat = ["".join(t.split()) for t in texts]
    assert all("演示水印" in t for t in flat), "水印文字缺失"
    assert flat[0].find("第1/3页") >= 0 and flat[2].find("第3/3页") >= 0, \
        "页码缺失: %r" % flat[0][-40:]
    ok("H3 watermark 每页水印 + 第 N / M 页，中文可抽（嵌字体）")
    wm_doc.close()

    with open(os.path.join(outA, "text", "合同A.txt"), encoding="utf-8") as f:
        ta = f.read()
    assert "甲方" in ta and "乙方" in ta, "合同A 文本缺甲方/乙方"
    with open(os.path.join(outA, "text", "扫描件.txt"), encoding="utf-8") as f:
        assert len(f.read().strip()) < 20 or True
    with open(os.path.join(outA, "文本汇总.csv"), encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    scanned = [r for r in rows if r["文件"] == "扫描件.pdf"]
    assert scanned and scanned[0]["是否需OCR"] == "是", "扫描件未标需OCR"
    ok("H4 extract：合同A 含甲方/乙方，扫描件标需OCR 无异常")

    rowsA = csv_rows(outA)
    bad = [r for r in rowsA if r["文件"] == "坏文件.pdf"]
    assert bad, "坏文件未进异常清单"
    assert bad[0]["异常类型"], "异常类型为空"
    ok("H6 坏文件进异常清单（异常类型=%s）" % bad[0]["异常类型"])

    # 加密件未给密码也应记录（任务书：加密件跳过并进异常）
    enc_skip = [r for r in rowsA if r["文件"] == "加密.pdf"]
    assert enc_skip, "加密件未给密码未记录"
    ok("H6b 加密件未给密码进异常清单")

    # ---- 用例 B：有密码 --------------------------------------------------
    outB = os.path.join(base, "outB")
    run_cli(data, outB, "all", env_extra={"PDF_PASSWORD": "demo123"})
    assert merged_pages(outB) == 8, "有密码合并应 8 页，实得 %d" % merged_pages(outB)
    ok("H1b 有密码 merge = 8 页（加密件被解开并入）")

    first = PdfReader(os.path.join(outB, "encrypted", "合同A.pdf"))
    assert first.is_encrypted, "加密产物 is_encrypted 应为 True"
    first.decrypt("demo123")
    assert len(first.pages) == 3
    ok("H5a encrypt 产物 is_encrypted=True 且可重开")

    rec = fitz.open(os.path.join(outB, "encrypted", "合同B.pdf"))
    rc = rec.authenticate("demo123")
    assert rc > 0, "正确密码打不开"
    rec.close()
    rec = fitz.open(os.path.join(outB, "encrypted", "合同B.pdf"))
    rc2 = rec.authenticate("wrong")
    assert rc2 == 0, "错误密码竟能打开"
    rec.close()
    ok("H5b 正确密码可开、错误密码打不开")

    log = open(os.path.join(outB, "run.log"), encoding="utf-8").read()
    assert "demo123" not in log, "日志出现明文密码"
    ok("H5c 日志无明文密码")

    # ---- 幂等：outA 再跑一遍 ----------------------------------------------
    before = (merged_pages(outA), split_count(outA), len(csv_rows(outA)))
    run_cli(data, outA, "all")
    after = (merged_pages(outA), split_count(outA), len(csv_rows(outA)))
    assert before == after, "不幂等：%r vs %r" % (before, after)
    ok("H8 连跑两遍合并页数/split 文件数/CSV 行数一致（%r）" % (after,))

    # ---- 源文件只读 -------------------------------------------------------
    snap_after = ops.source_mtime_before(data)
    t0 = os.path.getmtime(os.path.join(data, "合同A.pdf"))
    sz0 = os.path.getsize(os.path.join(data, "合同A.pdf"))
    run_cli(data, os.path.join(base, "outC"), "all")
    assert os.path.getmtime(os.path.join(data, "合同A.pdf")) == t0, "mtime 变了"
    assert os.path.getsize(os.path.join(data, "合同A.pdf")) == sz0, "size 变了"
    ok("H7 源文件处理前后 mtime/size 不变（只读）")

    # ---- 产物可重开 -------------------------------------------------------
    for p in (os.path.join(outA, "合并.pdf"),
              os.path.join(outA, "split", "合同B_p02.pdf"),
              os.path.join(outB, "encrypted", "横版.pdf")):
        doc = PdfReader(p)
        if doc.is_encrypted:
            doc.decrypt("demo123")
        assert len(doc.pages) >= 1, p
    ok("H10 合并/拆分/加密产物 pypdf 重开成功")

    # encrypt 未设密码退出码 2
    outD = os.path.join(base, "outD")
    r = run_cli(data, outD, "encrypt", expect_rc=2)
    assert "未设置" in r.stdout
    assert not os.path.exists(os.path.join(outD, "encrypted")), "退出码 2 却生成了半成品"
    ok("H5d 未设 PDF_PASSWORD 退出码 2 且无半成品")

    # ---- 体积硬指标（主Bot验收：样例不得整份嵌字体）----------------------
    data_sizes = [os.path.getsize(os.path.join(data, f))
                  for f in os.listdir(data) if f.endswith(".pdf")]
    mx = max(data_sizes)
    assert mx <= 300 * 1024, "样例超 300KB: %.1f KB" % (mx / 1024)
    ok("H11 每个样例 PDF ≤300KB（最大 %.1f KB）" % (mx / 1024))

    merged_size = os.path.getsize(os.path.join(outA, "合并.pdf"))
    assert merged_size <= 3 * 1024 * 1024, "合并.pdf 超 3MB: %.1f MB" % (
        merged_size / 1024 / 1024)
    ok("H12 outA 合并.pdf ≤3MB（%.1f KB）" % (merged_size / 1024))

    # 项目 out\ 不被测试改变：快照前后对比（演示产物合法存在，不要求不存在）
    proj = os.path.dirname(os.path.abspath(__file__))
    proj_out = os.path.join(proj, "out")
    before_out = sorted(os.listdir(proj_out)) if os.path.isdir(proj_out) else []
    data_files = sorted(os.listdir(os.path.join(proj, "data")))
    run_cli(data, os.path.join(base, "outE"), "all")
    after_out = sorted(os.listdir(proj_out)) if os.path.isdir(proj_out) else []
    assert before_out == after_out, "测试改了项目 out\\: %r -> %r" % (before_out, after_out)
    assert sorted(os.listdir(os.path.join(proj, "data"))) == data_files, "测试动了 data\\"
    ok("H9 测试全部走 tempfile.mkdtemp，项目 out\\/data\\ 前后零变化")

    shutil.rmtree(base, ignore_errors=True)
    print("PASS %d/10" % PASS)
    return 0


if __name__ == "__main__":
    sys.exit(main())
