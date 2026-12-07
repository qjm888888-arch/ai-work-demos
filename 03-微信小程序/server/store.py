# -*- coding: utf-8 -*-
"""store.py — 内存数据 + JSON 落盘（services.json / orders.json）

生产化替换点：内存 dict → MySQL + Redis（时段占用用 Redis SETNX 分布式锁）。
"""
import json
import pathlib
import re
import threading
import uuid

BASE = pathlib.Path(__file__).resolve().parent
DATA_DIR = BASE / "data"
ORDERS_FILE = DATA_DIR / "orders.json"

# 手机号校验：1 开头、第二位 3-9、共 11 位数字
PHONE_RE = re.compile(r"^1[3-9]\d{9}$")

# 订单状态机：待服务 → 已服务 / 已取消
STATUS_PENDING = "待服务"
STATUS_DONE = "已服务"
STATUS_CANCELLED = "已取消"

_lock = threading.Lock()  # 防同进程并发重复占时段
_orders = {}  # order_id -> order dict


def load_services():
    """从 data/services.json 读取虚构服务项。"""
    with open(DATA_DIR / "services.json", encoding="utf-8") as f:
        return json.load(f)


def _load_orders():
    """启动时把落盘的订单读回内存（orders.json 不存在则空）。"""
    global _orders
    if ORDERS_FILE.exists():
        _orders = json.loads(ORDERS_FILE.read_text(encoding="utf-8"))
    _orders = {o["order_id"]: o for o in _orders.values()}


def _save_orders():
    """落盘用临时文件 + 原子替换，避免写一半损坏。"""
    tmp = ORDERS_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(_orders, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(ORDERS_FILE)


def new_order_id():
    return "ORD" + uuid.uuid4().hex[:12].upper()


def _is_occupied(slot, service_id, date, phone=None):
    """时段是否已被占：同服务同日同时段存在「待服务」订单即占用。
    phone 参数用于排除自身订单（预留，当前场景不触发）。"""
    for o in _orders.values():
        if o["status"] == STATUS_PENDING and o["service_id"] == service_id \
                and o["date"] == date and o["slot"] == slot:
            return True
    return False


def create_order(payload):
    """创建预约。返回 (order_dict, error, status_code)。"""
    with _lock:
        service_id = payload.get("service_id", "")
        date = payload.get("date", "")
        slot = payload.get("slot", "")
        phone = payload.get("phone", "")
        name = str(payload.get("name", "")).strip()

        services = {s["service_id"]: s for s in load_services()}
        if service_id not in services:
            return None, "服务不存在，请从服务列表重新选择", 400
        if not PHONE_RE.fullmatch(phone):
            return None, "手机号格式不正确（需 11 位，1 开头）", 400
        if not date or not slot:
            return None, "请选择预约日期与时段", 400
        if not name:
            return None, "请填写联系人姓名", 400
        if _is_occupied(slot, service_id, date):
            return None, "该时段已被预约，请换一个时段", 409

        order = {
            "order_id": new_order_id(),
            "service_id": service_id,
            "service_name": services[service_id]["name"],
            "price": services[service_id]["price"],
            "date": date,
            "slot": slot,
            "phone": phone,
            "name": name,
            "status": STATUS_PENDING,
        }
        _orders[order["order_id"]] = order
        _save_orders()
        return order, None, 201


def list_orders(phone=None):
    """按手机号查预约（不传 phone 返回全部，用于后台查看）。"""
    items = list(_orders.values())
    if phone:
        items = [o for o in items if o["phone"] == phone]
    return sorted(items, key=lambda o: (o["date"], o["slot"]))


def cancel_order(order_id):
    """取消预约：仅「待服务」可取消。"""
    with _lock:
        order = _orders.get(order_id)
        if not order:
            return None, "订单不存在", 404
        if order["status"] != STATUS_PENDING:
            return None, "订单已" + order["status"] + "，无法取消", 409
        order["status"] = STATUS_CANCELLED
        _save_orders()
        return order, None, 200


def slots_for(service_id, date):
    """返回该服务某天的时段可约性。"""
    services = {s["service_id"]: s for s in load_services()}
    if service_id not in services:
        return None, "服务不存在"
    result = []
    for slot in services[service_id]["slots"]:
        result.append({
            "slot": slot,
            "available": not _is_occupied(slot, service_id, date),
        })
    return result, None


_load_orders()  # 启动时读回落盘订单
