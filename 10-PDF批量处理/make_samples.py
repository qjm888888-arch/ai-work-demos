# -*- coding: utf-8 -*-
"""make_samples.py — 任务 10 演示数据生成（全部虚构，脚本生成，不联网）。

生成 6 个样例 PDF 到 data\\：
  合同A.pdf  3 页中文合同（正常多页）
  合同B.pdf  2 页不同标题（正常多页）
  扫描件.pdf 1 页，文字渲染成图片塞回（无文本层，抽取时标「需OCR」）
  加密.pdf   1 页，密码 demo123（未给密码时进异常清单）
  坏文件.pdf 约 2KB 坏字节（PDF 魔数 + 垃圾，解析异常不中断整批）
  横版.pdf   1 页，页面旋转 90°（旋转处理用例）
"""
import os
import sys

import fitz  # PyMuPDF（fitz 兼容名）
from pypdf import PdfWriter

# 数据样例用 fitz 内置 CJK 字体（china-s），不整份嵌 msyh.ttc——
# 整份嵌会让每个样例 19MB。产品水印仍嵌 msyh.ttc（见 ops.watermark）。
CJK_FONT = "china-s"


def _text_page(doc, lines, w=595, h=842):
    page = doc.new_page(width=w, height=h)
    y = 90
    for line in lines:
        page.insert_text((72, y), line, fontsize=13, fontname=CJK_FONT)
        y += 30
    return page


def _save(doc, path):
    """保存前 subset_fonts：只嵌实际用到的字形，样例保持小体积。"""
    doc.subset_fonts()
    doc.save(path)
    doc.close()


def sample_contract_a(path):
    doc = fitz.open()
    _text_page(doc, [
        "演示服务合同 A",
        "甲方：火龙善昕信息技术工作室",
        "乙方：示例科技有限公司",
        "合同金额：人民币壹万贰仟元整（¥12000.00）",
        "服务内容：数据清洗与表格处理",
        "交付周期：签订之日起五个工作日",
        "本合同一式两份，甲乙双方各执一份",
    ])
    _text_page(doc, [
        "演示服务合同 A（续）",
        "付款方式：验收合格后十个工作日内付清",
        "违约责任：任何一方违约应承担相应损失",
        "争议解决：双方协商不成提交本地仲裁",
        "附件：服务明细表",
        "签署日期：2026年12月1日",
        "（以下无正文）",
    ])
    _text_page(doc, [
        "演示服务合同 A（续二）",
        "保密条款：双方对合作信息负有保密义务",
        "知识产权：交付成果归甲方所有",
        "变更条款：书面确认后方可变更",
        "生效条件：双方签字盖章后生效",
    ])
    _save(doc, path)


def sample_contract_b(path):
    doc = fitz.open()
    _text_page(doc, [
        "采购确认单 B",
        "采购方：示例商贸有限公司",
        "供应商：示例科技有限公司",
        "采购明细：办公耗材一批",
        "总金额：人民币叁仟陆佰元整",
    ])
    _text_page(doc, [
        "采购确认单 B（续）",
        "交货方式：送货上门",
        "验收标准：按订单明细逐项核对",
        "结算周期：月结三十天",
    ])
    _save(doc, path)


def sample_scanned(path):
    """文字渲染成图片再塞回 → PDF 无文本层，抽取时标「需OCR」。"""
    src = fitz.open()
    page = _text_page(src, [
        "扫描件演示页",
        "此页文字已渲染为图片，无文本层",
        "抽取工具会将其标记为需OCR",
    ])
    pix = page.get_pixmap(dpi=150)
    out = fitz.open()
    img_page = out.new_page(width=595, height=842)
    # PNG pixmap 直接塞会 6MB+；转 JPEG 流插入，体积降到百 KB 级
    img_page.insert_image(img_page.rect, stream=pix.tobytes("jpeg"))
    out.save(path)
    out.close()
    src.close()


def sample_encrypted(path):
    doc = fitz.open()
    _text_page(doc, [
        "加密演示文件",
        "本文件已加密，密码为 demo123",
        "未提供密码时处理工具应将其记入异常清单",
    ])
    tmp = path + ".plain"
    _save(doc, tmp)
    # 用 pypdf 加密（结构操作归 pypdf）
    writer = PdfWriter()
    writer.append(tmp)
    writer.encrypt(user_password="demo123")
    with open(path, "wb") as f:
        writer.write(f)
    os.remove(tmp)


def sample_bad(path):
    """约 2KB 的坏字节：PDF 魔数 + 确定性伪随机垃圾，解析必失败。"""
    body = bytes((i * 7 + 3) % 256 for i in range(1900))
    with open(path, "wb") as f:
        f.write(b"%PDF-1.4\n" + body)


def sample_rotated(path):
    doc = fitz.open()
    page = _text_page(doc, [
        "横版演示页",
        "本页已旋转 90 度",
        "合并/拆分时应保留页面旋转属性",
    ])
    page.set_rotation(90)
    _save(doc, path)


def main(data_dir):
    os.makedirs(data_dir, exist_ok=True)
    gen = [
        ("合同A.pdf", sample_contract_a),
        ("合同B.pdf", sample_contract_b),
        ("扫描件.pdf", sample_scanned),
        ("加密.pdf", sample_encrypted),
        ("坏文件.pdf", sample_bad),
        ("横版.pdf", sample_rotated),
    ]
    for name, fn in gen:
        fn(os.path.join(data_dir, name))
        print("生成", name)
    print("样例生成完毕 ->", data_dir)


if __name__ == "__main__":
    d = sys.argv[1] if len(sys.argv) > 1 else os.path.join(
        os.path.dirname(os.path.abspath(__file__)), "data")
    main(d)
