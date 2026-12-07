# -*- coding: utf-8 -*-
"""validate.py — 校验 + 去重 + 异常判定

判定顺序（同一张图可叠加多条原因）：
  1. 必填缺失：编号/日期/单位/用途任一为 None；金额为 None → missing_amount
  2. 日期非法（11月31日这类日历不存在的日期）→ bad_date
  3. 金额 ≤ 0 → amount_le_zero
  4. 识别置信度低（整图平均置信度 < 阈值）→ low_confidence
  5. 编号重复：与已入账编号相同 → dup_id（保留首张，其余进异常）
无异常的 → 台账。
"""
import copy

from extract import _parse_date

CONF_THRESHOLD = 0.60   # 整图平均置信度阈值（低于 → low_confidence）
REQUIRED = ["单据编号", "日期", "受票单位", "金额", "用途"]


def validate_record(record, seen_ids):
    """record = {"file", "fields", "avg_conf"} → (ok, reasons: list[str])"""
    reasons = []
    f = record["fields"]
    missing_name = {"单据编号": "id", "日期": "date", "受票单位": "unit",
                    "用途": "purpose", "金额": "amount"}
    for key in REQUIRED:
        if not f.get(key):
            reasons.append("missing_" + missing_name[key])
    if f.get("日期"):
        _, legal = _parse_date(f["日期"])
        if not legal:
            reasons.append("bad_date")
    if f.get("金额") is not None and f["金额"] <= 0:
        reasons.append("amount_le_zero")
    if record.get("avg_conf", 1.0) < CONF_THRESHOLD:
        reasons.append("low_confidence")
    if f.get("单据编号") and f["单据编号"] in seen_ids:
        reasons.append("dup_id")
    return (not reasons), sorted(set(reasons))


def run_validation(records):
    """records = extract 后的记录列表 → (ledger, anomalies)。

    ledger: 正常记录（附加 reasons=[]）；anomalies: 异常记录（附加 reasons）。
    重复编号：首张入账，后续进异常（dup_id）。
    """
    ledger, anomalies = [], []
    seen_ids = set()          # 已入账的编号（去重基准）
    for rec in records:
        rec = copy.deepcopy(rec)
        ok, reasons = validate_record(rec, seen_ids)
        rec["reasons"] = reasons
        if ok:
            ledger.append(rec)
            if rec["fields"].get("单据编号"):
                seen_ids.add(rec["fields"]["单据编号"])
        else:
            anomalies.append(rec)
    return ledger, anomalies
