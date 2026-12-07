# -*- coding: utf-8 -*-
"""ops.py — 任务 10 批量 PDF 处理核心：merge/split/watermark/extract/encrypt。

约定（任务书主 Bot 经验照做）：
- 只读源文件：源只 open 读，输出一律写 out\，先写 .tmp 再 os.replace。
- pypdf 管结构（合并/拆分/加密），fitz 管内容（文字/水印/页码）。
- 中文水印嵌字体：Windows 用 msyh.ttc，Linux/CI 用系统 CJK 字体，
  都没有则用 PyMuPDF 内置 china-s；浅灰、不遮正文。
- 加密 PDF 先 is_encrypted 探测；密码只从环境变量来，不落日志。
- 扫描件判定：get_text().strip() 长度 < 20 → 标「需OCR」。
- 坏文件逐个 try/except 记 异常清单.csv，整批继续。
- CSV 一律 utf-8-sig（带 BOM）。
"""
import csv
import os
import time

import fitz  # PyMuPDF（内容层：文字/水印/页码）
from pypdf import PdfReader, PdfWriter

FONT_FILE = "C:/Windows/Fonts/msyh.ttc"
FONT_NAME = "msyh"
if not os.path.exists(FONT_FILE):  # 非 Windows / CI：找系统 CJK 字体，最后退内置
    for _p in (
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJKsc-Regular.otf",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/truetype/droid/DroidSansFallbackFull.ttf",
    ):
        if os.path.exists(_p):
            FONT_FILE, FONT_NAME = _p, "cjk"
            break
    else:
        FONT_FILE, FONT_NAME = None, "china-s"  # PyMuPDF 内置 CJK 字体
EXTRACT_CHAR_THRESHOLD = 20  # 少于 20 字符视为无文本层 → 需OCR
CSV_COLS = ["文件", "操作", "异常类型", "异常信息"]


def _atomic_write(path, writer_fn):
    """先写 .tmp 再 os.replace：失败不留半成品。"""
    tmp = path + ".tmp"
    writer_fn(tmp)
    os.replace(tmp, path)


def _log_line(run_log, op, total, ok, fail, elapsed):
    run_log.write("%s | %s | 处理 %d | 成功 %d | 失败 %d | %.2fs\n"
                  % (time.strftime("%Y-%m-%d %H:%M:%S"), op, total, ok, fail, elapsed))


def _add_exception(rows, fname, op, exc):
    rows.append([fname, op, type(exc).__name__, str(exc)[:200]])


def _pypdf_open(path, password=None):
    """pypdf 打开；加密件有密码则解密（merge/split 用）。"""
    reader = PdfReader(path)
    if reader.is_encrypted:
        if not password:
            raise RuntimeError("加密文件未提供密码")
        reader.decrypt(password)
    return reader


def _fitz_open(path, password=None):
    """fitz 打开；加密件有密码则认证（watermark/extract 用）。"""
    doc = fitz.open(path)
    if doc.needs_pass and password:
        if not doc.authenticate(password):
            raise RuntimeError("密码错误")
    return doc


def _probe(data_dir, password=None):
    """探测每个源文件：路径 + 可读页数 + 是否加密。

    返回 (ok_list, encrypted_list, rows)；坏文件/损坏进 rows，不中断。
    加密文件：给了密码且密码正确 → 视为可读进 ok；没给密码 → 进 encrypted。
    """
    ok, encrypted, rows = [], [], []
    for name in sorted(os.listdir(data_dir)):
        path = os.path.join(data_dir, name)
        if not name.lower().endswith(".pdf"):
            continue
        try:
            reader = PdfReader(path)
            if reader.is_encrypted:
                if password:
                    try:
                        reader.decrypt(password)
                        ok.append((path, len(reader.pages)))
                        continue
                    except Exception:
                        pass  # 密码错：当作不可读，进 encrypted
                encrypted.append(path)
                _add_exception(rows, name, "探测",
                               "加密文件未提供密码，跳过")
                continue
            ok.append((path, len(reader.pages)))
        except Exception as exc:  # 坏文件：记清单，整批继续
            _add_exception(rows, name, "探测", exc)
    return ok, encrypted, rows


def merge(data_dir, out_dir, password=None, run_log=None):
    """所有可读 PDF 按文件名排序合成 合并.pdf，每份加书签（文件名）。

    有 PDF_PASSWORD 时加密件以其解开并入（8 页用例）；无密码时加密件
    跳过并进异常清单（7 页用例）。
    """
    ok, _, rows = _probe(data_dir, password)
    out = os.path.join(out_dir, "合并.pdf")
    _atomic_write(out, lambda tmp: _do_merge(tmp, ok, password))
    # 验收口径是「合并页数」，不是可读文件数：total_pages = 各文件页数之和
    total_pages = sum(n for _, n in ok)
    return {"合并.pdf": total_pages}, rows


def _do_merge(tmp, ok, password):
    writer = PdfWriter()
    for path, _ in ok:
        reader = _pypdf_open(path, password)
        base_page = len(writer.pages)
        writer.append(reader)
        writer.add_outline_item(os.path.basename(path), page_number=base_page)
    with open(tmp, "wb") as f:
        writer.write(f)


def split(data_dir, out_dir, password=None, run_log=None):
    ok, _, rows = _probe(data_dir, password)
    split_dir = os.path.join(out_dir, "split")
    os.makedirs(split_dir, exist_ok=True)
    pages_made = 0
    for path, n_pages in ok:
        reader = _pypdf_open(path, password)
        base = os.path.splitext(os.path.basename(path))[0]
        for i in range(n_pages):
            w = PdfWriter()
            w.append(reader, pages=(i, i + 1))
            out = os.path.join(split_dir, "%s_p%02d.pdf" % (base, i + 1))
            _atomic_write(out, lambda t, r=reader, p=i: _write_one(t, r, p))
            pages_made += 1
    return {"split": pages_made}, rows


def _write_one(tmp, reader, page_index):
    w = PdfWriter()
    w.append(reader, pages=(page_index, page_index + 1))
    with open(tmp, "wb") as f:
        w.write(f)


def watermark(data_dir, out_dir, text="演示水印", password=None, run_log=None):
    """每页对角浅灰水印 + 右下角「第 N / M 页」；中文嵌字体，不乱码。"""
    ok, _, rows = _probe(data_dir, password)
    wm_dir = os.path.join(out_dir, "watermarked")
    os.makedirs(wm_dir, exist_ok=True)
    made = 0
    for path, _ in ok:
        try:
            doc = _fitz_open(path, password)
            n = len(doc)
            for i, page in enumerate(doc):
                rect = page.rect
                cx, cy = rect.width / 2, rect.height / 2
                # 对角水印：浅灰、旋转 45、大小适中，不遮正文
                page.insert_text(
                    (cx - 120, cy), text, fontsize=28, color=(0.78, 0.78, 0.78),
                    fontfile=FONT_FILE, fontname=FONT_NAME,
                    morph=(fitz.Point(cx - 120, cy),
                           fitz.Matrix(0.6, 0).prerotate(45)),  # 绕该点旋转 45 度
                )
                # 右下角页码
                page.insert_text(
                    (rect.width - 130, rect.height - 30),
                    "第 %d / %d 页" % (i + 1, n), fontsize=9,
                    color=(0.35, 0.35, 0.35),
                    fontfile=FONT_FILE, fontname=FONT_NAME,
                )
            out = os.path.join(wm_dir, os.path.basename(path))
            # 嵌 msyh.ttc 满足「别的机器不变方框」要求，但 subset 只嵌
            # 实际用到的字形，避免每份产物 19MB
            doc.subset_fonts()
            _atomic_write(out, lambda t: doc.save(t, garbage=3))
            doc.close()
            made += 1
        except Exception as exc:
            _add_exception(rows, os.path.basename(path), "watermark", exc)
    return {"watermarked": made}, rows


def extract(data_dir, out_dir, password=None, run_log=None):
    """抽文字：out\\text\\<原名>.txt + out\\文本汇总.csv（utf-8-sig）。"""
    ok, _, rows = _probe(data_dir, password)
    text_dir = os.path.join(out_dir, "text")
    os.makedirs(text_dir, exist_ok=True)
    summary_rows = []
    for path, _ in ok:
        name = os.path.basename(path)
        try:
            doc = _fitz_open(path, password)
            parts = []
            total_chars = 0
            for i, page in enumerate(doc):
                t = page.get_text().strip()
                total_chars += len(t)
                parts.append("[第 %d 页]\n%s\n" % (i + 1, t or "（本页无文本层）"))
            need_ocr = total_chars < EXTRACT_CHAR_THRESHOLD
            with open(os.path.join(text_dir, os.path.splitext(name)[0] + ".txt"),
                      "w", encoding="utf-8") as f:
                f.write("".join(parts))
            summary_rows.append([name, len(doc), total_chars,
                                 "是" if need_ocr else "否"])
            doc.close()
        except Exception as exc:
            _add_exception(rows, name, "extract", exc)
    csv_path = os.path.join(out_dir, "文本汇总.csv")
    _atomic_write(csv_path, lambda t: _write_summary(t, summary_rows))
    return {"text": len(summary_rows), "csv": len(summary_rows)}, rows


def _write_summary(tmp, rows):
    with open(tmp, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["文件", "页", "字符数", "是否需OCR"])
        w.writerows(rows)


def encrypt(data_dir, out_dir, password, run_log=None):
    ok, encrypted_src, rows = _probe(data_dir, password)
    if password is None:
        raise RuntimeError("PDF_PASSWORD 环境变量未设置，拒绝加密输出")
    enc_dir = os.path.join(out_dir, "encrypted")
    os.makedirs(enc_dir, exist_ok=True)
    made = 0
    for path, _ in ok:
        _encrypt_one(path, enc_dir, password)
        made += 1
    if password:
        for path in encrypted_src:
            try:
                _encrypt_one(path, enc_dir, password)
                made += 1
            except Exception as exc:
                _add_exception(rows, os.path.basename(path), "encrypt", exc)
    return {"encrypted": made}, rows


def _encrypt_one(path, enc_dir, password):
    reader = _pypdf_open(path, password)
    writer = PdfWriter()
    writer.append(reader)
    out = os.path.join(enc_dir, os.path.basename(path))
    _atomic_write(out, lambda t: _write_encrypted(t, writer, password))


def _write_encrypted(tmp, writer, password):
    writer.encrypt(user_password=password)
    with open(tmp, "wb") as f:
        writer.write(f)


def write_exceptions(out_dir, rows):
    """异常清单.csv：utf-8-sig；无失败也写表头，便于断言。"""
    path = os.path.join(out_dir, "异常清单.csv")
    _atomic_write(path, lambda t: _write_exc(t, rows))
    return path


def _write_exc(tmp, rows):
    with open(tmp, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(CSV_COLS)
        w.writerows(rows)


def source_mtime_before(data_dir):
    """处理前快照源文件 mtime/size（只读校验用）。"""
    snap = {}
    for name in sorted(os.listdir(data_dir)):
        p = os.path.join(data_dir, name)
        if name.lower().endswith(".pdf"):
            snap[name] = (os.path.getmtime(p), os.path.getsize(p))
    return snap
