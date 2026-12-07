# -*- coding: utf-8 -*-
"""clean.py — 清洗规则（纯函数，reconcile 调用，无 CLI）。

三条硬规则（主Bot 踩坑清单）：
  1. 金额一律 Decimal(str(x))，禁止 float 累加
  2. 日期按优先级多格式解析，解析后校验合法性（非法进异常清单）
  3. 名称：去首尾空白 → 全角转半角 → 别名归一（别名表来自供应商台账）
"""
import re
import unicodedata
from datetime import datetime
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

# 日期解析优先级（fromisoformat → 中文 → 斜杠 → 日-月-年）
DATE_FORMATS = [
    ("%Y-%m-%d", "ISO"),
    ("%Y年%m月%d日", "中文年月日"),
    ("%Y/%m/%d", "斜杠"),
    ("%d-%m-%Y", "日-月-年"),
]

# 全角→半角（只处理 ASCII 区全角码点 U+FEE0..；NFKC 会对汉字做兼容展开，不走它）。
# ⚠️ str.translate 的 dict 键必须是 int 码点——字符键是静默 no-op（2026-12-06 踩过）
_FULL2HALF = {ord(c) + 0xFEE0: c for c in
              "0123456789." +
              "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"}


def to_halfwidth(text):
    """全角 ASCII 区转半角（汉字不动）。"""
    return str(text).translate(_FULL2HALF)


def parse_amount(raw):
    """¥1,234.56 / (1,234.56) / １２３４.５６ / 1,234.56 → Decimal（两位小数）。

    返回 None 表示解析失败。括号负数：会计惯例 (x) = -x。
    """
    if raw is None:
        return None
    s = str(raw).strip()
    if not s:
        return None
    neg = False
    if s.startswith("(") and s.endswith(")"):
        neg = True
        s = s[1:-1]
    s = to_halfwidth(s)
    s = s.replace("¥", "").replace("￥", "").replace(",", "").replace("，", "")
    s = s.replace("元", "").replace(" ", "")
    try:
        d = Decimal(s)
    except InvalidOperation:
        return None
    if not d.is_finite():
        return None
    return (-d if neg else d).quantize(Decimal("0.01"), ROUND_HALF_UP)


def parse_date(raw):
    """多格式日期解析 → datetime.date；非法（2026-02-30）返回 None。

    strptime + datetime() 双重校验：格式过了但日历非法的（如 2 月 30 日）
    会在 fromisoformat/strptime 阶段抛 ValueError。
    """
    if raw is None:
        return None
    s = str(raw).strip()
    if not s:
        return None
    s = to_halfwidth(s)
    # 交易时间可能带时分（2026-11-03 10:22:00）——只取日期部分
    s = s.split(" ")[0].split("T")[0]
    for fmt, _label in DATE_FORMATS:
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    try:                                   # 兜底：ISO with time part
        return datetime.fromisoformat(s).date()
    except ValueError:
        return None


def load_alias_map(data_dir):
    """从供应商台账读 别名→规范名 映射（规范名也在表内）。"""
    import pathlib
    import openpyxl
    p = pathlib.Path(data_dir) / "供应商台账.xlsx"
    if not p.exists():
        return {}
    wb = openpyxl.load_workbook(p, read_only=True, data_only=True)
    ws = wb.active
    mapping = {}
    for row in ws.iter_rows(min_row=2, values_only=True):
        if not row or not row[0]:
            continue
        canonical = str(row[0]).strip()
        mapping[canonical] = canonical
        aliases = str(row[1]).strip() if len(row) > 1 and row[1] else ""
        for alias in re.split("[、,，;；]", aliases):
            alias = alias.strip()
            if alias:
                mapping[alias] = canonical
    wb.close()
    return mapping


def normalize_name(raw, alias_map):
    """去首尾空白 → 全角转半角 → 别名归一；已是规范名则不变。"""
    if raw is None:
        return ""
    s = to_halfwidth(str(raw)).strip()
    s = re.sub(r"\s+", "", s)              # 名称内多空格一并去（柳州 鑫达）
    return alias_map.get(s, s)


def clean_orders(rows, alias_map):
    """订单清洗 → (保留表, 非法日期清单, 重复清单)。

    行结构：dict(订单号, 日期, 供应商, 金额, 备注)
    去重按业务键 (订单号, 日期, 金额)——备注差一空格不算同一条（主Bot 坑5）。
    """
    IllegalDate, Duplicate, seen_keys = [], [], set()
    kept = []
    for r in rows:
        d = parse_date(r.get("日期"))
        amt = parse_amount(r.get("金额"))
        if d is None or amt is None:
            IllegalDate.append({"原始行": dict(r), "原因": "日期或金额解析失败"})
            continue
        sup = normalize_name(r.get("供应商"), alias_map)
        no = str(r.get("订单号", "")).strip()
        key = (no, str(d), str(amt))          # 业务键不含备注
        if key in seen_keys:
            Duplicate.append({"保留订单号": no, "重复行": dict(r)})
            continue
        seen_keys.add(key)
        kept.append({"订单号": no, "日期": d.isoformat(), "供应商": sup,
                     "金额": amt, "备注": str(r.get("备注", "")).strip()})
    return kept, IllegalDate, Duplicate


def clean_bank(rows, alias_map):
    """流水清洗 → (保留表, 解析失败清单)。户名同样别名归一。"""
    failed, kept = [], []
    for r in rows:
        d = parse_date(r.get("交易时间"))
        amt = parse_amount(r.get("金额"))
        if d is None or amt is None:
            failed.append({"原始行": dict(r), "原因": "交易时间/金额解析失败"})
            continue
        kept.append({"日期": d.isoformat(),
                     "户名": normalize_name(r.get("对方户名"), alias_map),
                     "金额": amt, "摘要": str(r.get("摘要", "")).strip()})
    return kept, failed
