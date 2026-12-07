# -*- coding: utf-8 -*-
"""make_samples.py — 用 PIL 生成 24 张虚构费用报销单图片 + ground_truth.json

全部虚构（公司名/编号/金额/用途均为编造），不碰真实数据。
布局：标题居中大字，五行标签+值，黑字白底大字号，OCR 好识别。
故意埋 6 张异常：2 缺金额 / 2 非法日期（2026年11月31日）/ 2 编号重复。
"""
import json
import pathlib
import random

from PIL import Image, ImageDraw, ImageFont

ROOT = pathlib.Path(__file__).resolve().parent
SAMPLES = ROOT / "samples"

FONT_CANDIDATES = [
    r"C:\Windows\Fonts\simhei.ttf",   # 黑体
    r"C:\Windows\Fonts\simsun.ttc",   # 宋体
    r"C:\Windows\Fonts\msyh.ttc",     # 微软雅黑
]


def load_font(size):
    for p in FONT_CANDIDATES:
        try:
            return ImageFont.truetype(p, size)
        except Exception:
            continue
    return ImageFont.load_default()


W, H = 900, 760
MARGIN = 70
LINE_GAP = 92

FONT_TITLE = load_font(52)
FONT_LABEL = load_font(30)
FONT_VALUE = load_font(42)  # 值字号加大，保证编号字母识别率


def draw_receipt(path, fields):
    """画一张单据。fields 里缺的键画占位横线。"""
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)

    title = "费用报销单"
    tw = d.textlength(title, font=FONT_TITLE)
    d.text(((W - tw) / 2, 60), title, fill="black", font=FONT_TITLE)
    d.line([(MARGIN, 150), (W - MARGIN, 150)], fill="black", width=3)

    y = 210
    for label, key in [
        ("单据编号", "编号"),
        ("日期", "日期"),
        ("受票单位", "单位"),
        ("金额", "金额"),
        ("用途", "用途"),
    ]:
        d.text((MARGIN, y), label + "：", fill="black", font=FONT_LABEL)
        value = fields.get(key)
        if value is None:
            # 缺失字段：画长横线代替内容
            d.line([(MARGIN + 130, y + 40), (W - MARGIN - 40, y + 40)],
                   fill="gray", width=2)
        else:
            color = "black"
            d.text((MARGIN + 130, y - 4), str(value), fill=color,
                   font=FONT_VALUE)
        y += LINE_GAP

    # 表尾签章区（纯装饰）
    d.line([(MARGIN, H - 120), (W - MARGIN, H - 120)], fill="gray", width=1)
    d.text((MARGIN, H - 90), "报销人签字：____________    审批人签字：____________",
           fill="gray", font=FONT_LABEL)
    img.save(path)


def main():
    SAMPLES.mkdir(exist_ok=True)
    rng = random.Random(20261206)

    companies = [
        "柳江宏远劳务服务部", "柳州鑫达建材经营部", "南宁捷运运输服务部",
        "桂林山水装饰工程部", "柳州永信电器维修服务部", "河池林丰苗木合作社",
        "来宾盛达家政服务部", "柳州嘉禾办公用品商行", "柳州宏图广告制作部",
        "柳州柳东新城物业服务中心",
    ]
    purposes = [
        "办公用品采购", "维修工具及耗材", "差旅交通费用", "宣传印刷品印制",
        "设备保养配件", "日常清洁耗材", "软件正版授权", "包装耗材采购",
        "实验检测试剂", "工程零星材料",
    ]

    gt = {"files": []}
    used_ids = set()

    def make_fields(idx, anomaly=None, dup_of=None):
        if dup_of:  # dup_of 传的是已生成的 fields 字典
            f = dict(dup_of)  # 复用编号，内容不同
            f["单位"] = rng.choice(companies)
            f["用途"] = rng.choice(purposes)
            f["日期"] = "2026-11-%02d" % rng.randint(1, 28)
            return f
        sid = "BX20261206%03d" % idx
        used_ids.add(sid)
        return {
            "编号": sid,
            "日期": "2026-11-%02d" % rng.randint(1, 28),
            "单位": rng.choice(companies),
            "金额": round(rng.uniform(100, 8000), 2),
            "用途": rng.choice(purposes),
        }

    # 18 张正常
    for i in range(1, 19):
        f = make_fields(i)
        draw_receipt(SAMPLES / ("sample_%03d.png" % i), f)
        gt["files"].append({
            "file": "sample_%03d.png" % i,
            "fields": {k: (str(v)) for k, v in f.items()},
            "anomaly": "none",
        })

    # 2 张缺金额（金额键置 None，画横线）
    for i in range(19, 21):
        f = make_fields(i)
        f["金额"] = None
        draw_receipt(SAMPLES / ("sample_%03d.png" % i), f)
        gt["files"].append({
            "file": "sample_%03d.png" % i,
            "fields": {k: (str(v) if v is not None else None) for k, v in f.items()},
            "anomaly": "missing_amount",
        })

    # 2 张非法日期 2026年11月31日（11月没有31）
    for i in range(21, 23):
        f = make_fields(i)
        f["日期"] = "2026年11月31日"
        draw_receipt(SAMPLES / ("sample_%03d.png" % i), f)
        gt["files"].append({
            "file": "sample_%03d.png" % i,
            "fields": {k: (str(v)) for k, v in f.items()},
            "anomaly": "bad_date",
        })

    # 2 张编号重复（复用第 1、2 张的编号，其余字段不同）
    for j, src in enumerate([1, 2], start=23):
        base = gt["files"][src - 1]["fields"]
        f = make_fields(j, dup_of=base)
        draw_receipt(SAMPLES / ("sample_%03d.png" % j), f)
        gt["files"].append({
            "file": "sample_%03d.png" % j,
            "fields": {k: (str(v)) for k, v in f.items()},
            "anomaly": "dup_id",
        })

    (SAMPLES / "ground_truth.json").write_text(
        json.dumps(gt, ensure_ascii=False, indent=1), encoding="utf-8")
    print("生成", len(gt["files"]), "张虚构单据 + ground_truth.json")


if __name__ == "__main__":
    main()
