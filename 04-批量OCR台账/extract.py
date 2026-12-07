# -*- coding: utf-8 -*-
"""extract.py — OCR 文本行 → 结构化五字段（受票单位/单据编号/日期/金额/用途）

布局自适应：
  - 标签与值同行（"受票单位:柳州鑫达建材经营部"）
  - 标签行与值行分行（"日期:" / "2026-11-20"）
  - 缺失字段画的是横线，OCR 拿不到值 → 该字段为 None

编号修复：
  本单据类型的编号规范为「BX + 8位日期戳 + 3位序号」（见 README）。
  easyocr 常把前缀字母 BX 误读成数字（如 "820261206001"），
  此时按规范把行首数字还原为 BX —— 抽取规则兜底，不改 ground_truth。

金额：去千分位、统一两位小数。
"""
import re

# 标签 → 字段键
LABELS = {
    "单据编号": "单据编号",
    "日期": "日期",
    "受票单位": "受票单位",
    "金额": "金额",
    "用途": "用途",
}

ID_PREFIX = "BX"          # 编号规范前缀（企业单据编号规范，README 声明）
ID_PATTERN = re.compile(r"^BX\d{11}$")  # BX + YYYYMMDD + 3位序号

# easyocr 常把前缀字母读成数字（"BX20261206001" → "820261206001"），
# 最多剥掉行首 2 个数字再与规范对齐
_MAX_LEADING_DIGITS = 2


def _split_label_value(text):
    """'日期:2026-11-20' / '单据编号：820261206001' → ('日期', '2026-11-20')"""
    m = re.match(r"^\s*([^:：]{2,5})\s*[:：]\s*(.*)$", text)
    if not m:
        return None, None
    return m.group(1).strip(), m.group(2).strip()


def _normalize_id(raw):
    """OCR 文本 → 规范编号。字母前缀被误读成数字时按 BX 规范还原。

    真值 BX20261206001；OCR 常读成 "820261206001"（X 丢失、B→8）。
    策略：纯数字串时，从行首剥掉 0~2 个数字，看剩余部分拼上 BX 是否合规。
    """
    text = re.sub(r"[\s，,、]", "", raw or "")
    if ID_PATTERN.match(text):              # 已经规范
        return text
    if not text or not text.isdigit():
        return text or None
    for strip in range(_MAX_LEADING_DIGITS + 1):
        if strip >= len(text):
            break
        digits = text[strip:]
        if ID_PATTERN.match(ID_PREFIX + digits):
            return ID_PREFIX + digits
    return text or None


def _normalize_amount(raw):
    """'1,286.50' / '1286.5' → 1286.50（float）；识别不出 → None"""
    text = (raw or "").replace(",", "").replace("，", "").strip()
    m = re.match(r"^(\d+)(?:\.(\d{1,2}))?$", text)
    if not m:
        return None
    whole, frac = m.group(1), m.group(2) or ""
    return round(float(whole + "." + frac), 2)


def _parse_date(raw):
    """'2026-11-20' / '2026年11月20日' → (iso或原样文本, 是否合法)"""
    text = (raw or "").strip()
    m = re.match(r"^(\d{4})[-年.](\d{1,2})[-月.](\d{1,2})日?$", text)
    if not m:
        return text, False
    y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
    legal = 1 <= mo <= 12 and 1 <= d <= 31
    if legal:
        try:
            import datetime
            datetime.date(y, mo, d)      # 具体日历合法性（如11月31日会抛错）
            legal = True
        except ValueError:
            legal = False
    return text, legal


def extract_fields(rows):
    """rows = ocr.py 的 [{"text","box","avg_conf"}] → 五字段 dict（值未校验）。"""
    fields = {"单据编号": None, "日期": None, "受票单位": None,
              "金额": None, "用途": None}
    pending_label = None
    for row in rows:
        text = (row["text"] or "").strip()
        label, value = _split_label_value(text)
        if label in LABELS:
            pending_label = LABELS[label]
            if value:                     # 标签与值同行
                fields[pending_label] = value
                pending_label = None
            continue
        if pending_label:                # 上一行只有标签，这一行是值
            fields[pending_label] = text
            pending_label = None
            continue
        # 标题/签章装饰行：忽略
    # 编号修复 + 金额/日期规范化
    if fields["单据编号"]:
        fields["单据编号"] = _normalize_id(fields["单据编号"])
    if fields["金额"]:
        fields["金额"] = _normalize_amount(fields["金额"])
    if fields["日期"]:
        fields["日期"], _ = _parse_date(fields["日期"])
    return fields


if __name__ == "__main__":
    import sys
    for p in sys.argv[1:]:
        from ocr import OcrRunner
        rows = OcrRunner().recognize(p)
        print(p, extract_fields(rows))
