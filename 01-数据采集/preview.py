# -*- coding: utf-8 -*-
"""把采集结果前 15 条渲染成一张预览图（用于案例展示/截图）。"""
import csv
import os
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
CSV = os.path.join(HERE, "data", "books.csv")
OUT = os.path.join(HERE, "data", "preview.png")
FONT = r"C:\Windows\Fonts\msyh.ttc"

W, H = 1240, 860
HEAD = "#305496"
ROW1 = "#ffffff"
ROW2 = "#f3f6fb"
TEXT = "#222222"
MUTED = "#666666"

f_title = ImageFont.truetype(FONT, 30)
f_sub = ImageFont.truetype(FONT, 18)
f_head = ImageFont.truetype(FONT, 19)
f_cell = ImageFont.truetype(FONT, 18)

rows = []
with open(CSV, encoding="utf-8-sig") as f:
    r = csv.reader(f)
    next(r)
    for i, row in enumerate(r):
        if i >= 15:
            break
        rows.append(row)

img = Image.new("RGB", (W, H), "#eef2f8")
d = ImageDraw.Draw(img)
d.rounded_rectangle([30, 30, W - 30, H - 30], radius=14, fill="white")

d.text((60, 58), "公开站点采集结果预览", font=f_title, fill=TEXT)
d.text((60, 102), "books.toscrape.com · 列表页 + 详情页 · 去重后导出 Excel / CSV", font=f_sub, fill=MUTED)

cols = [("标题", 60, 470), ("分类", 540, 150), ("价格(GBP)", 700, 110),
        ("评分", 820, 80), ("库存", 910, 80), ("UPC", 1000, 180)]
y = 150
# 表头
d.rounded_rectangle([50, y, W - 50, y + 44], radius=6, fill=HEAD)
for name, x, w in cols:
    d.text((x, y + 11), name, font=f_head, fill="white")
y += 44
for i, row in enumerate(rows):
    bg = ROW1 if i % 2 == 0 else ROW2
    d.rectangle([50, y, W - 50, y + 40], fill=bg)
    vals = [row[0][:26], row[1][:8], row[2], row[3], row[4], row[5]]
    for (name, x, w), v in zip(cols, vals):
        d.text((x, y + 9), str(v), font=f_cell, fill=TEXT)
    y += 40

d.text((60, H - 48), f"共 {sum(1 for _ in open(CSV, encoding='utf-8-sig')) - 1} 条记录 · 断点续跑 · 失败重试 · 限速 · 去重",
       font=f_sub, fill=MUTED)
img.save(OUT)
print("saved", OUT)
