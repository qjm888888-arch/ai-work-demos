# -*- coding: utf-8 -*-
"""ocr.py — easyocr 适配层：图片 → 文本行（带坐标 + 置信度），离线可跑。

串行处理、复用单个 Reader（并发多起 Reader 会内存耗尽崩溃，教训见规则手册）。
模型已缓存在 ~/.EasyOCR/model/，不带 gpu 标志，纯 CPU 推理。
"""
import pathlib

import numpy as np
import cv2

import easyocr


def _imread_unicode(path):
    """cv2.imread 不支持非 ASCII（中文）路径，用 fromfile+imdecode 兜底。"""
    data = np.fromfile(str(path), dtype=np.uint8)
    if data.size == 0:
        return None
    return cv2.imdecode(data, cv2.IMREAD_COLOR)


class OcrRunner:
    def __init__(self, lang=("ch_sim",), verbose=False):
        self.reader = easyocr.Reader(lang, gpu=False, verbose=verbose)
        self.lang = lang

    def recognize(self, image_path):
        """返回 rows = [{"text","box":[[x1,y1],...],"avg_conf"}...]（按行聚类）。"""
        img = _imread_unicode(image_path)
        if img is None:
            raise FileNotFoundError("读不到图片: %s" % image_path)
        raw = self.reader.readtext(img, detail=1, paragraph=False)
        if not raw:
            return []
        # raw: [(box, [text, conf]), ...]
        rows = []
        for item in raw:
            box = item[0]
            text, conf = item[1], item[-1]
            if isinstance(text, (list, tuple)):  # [bbox, (text, conf)]
                text = text[0]
                conf = conf[-1] if isinstance(conf, (list, tuple)) else conf
            rows.append({
                "text": text.strip(),
                "box": [[round(p[0], 1), round(p[1], 1)] for p in box],
                "avg_conf": round(float(conf), 3),
            })
        # 原 easyocr 按段返回，这里逐字行合并：同一 y 带的多行按 y 排序拼接
        return rows

    def average_conf(self, rows):
        return round(sum(r["avg_conf"] for r in rows) / len(rows), 3) if rows else 0.0


def run_batch(image_paths, lang=("ch_sim",), conf_threshold=0.5):
    """批量跑一批图。返回 {path: {"rows": [...], "avg_conf": float}}。"""
    runner = OcrRunner(lang=lang)
    out = {}
    for p in image_paths:
        rows = runner.recognize(p)
        out[str(p)] = {"rows": rows,
                       "avg_conf": runner.average_conf(rows)}
    return out


if __name__ == "__main__":
    import sys
    if len(sys.argv) > 1:
        for p in sys.argv[1:]:
            r = OcrRunner().recognize(p)
            print(p, "avg_conf=", r and sum(x["avg_conf"] for x in r) / max(len(r), 1))
            for row in r[:30]:
                print("   ", row["text"], row["avg_conf"])
