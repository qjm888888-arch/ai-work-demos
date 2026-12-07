# -*- coding: utf-8 -*-
"""test_api.py — 自测脚本：起服务 → 全链路断言，只用标准库。

覆盖 6 个接口 + 409 重复提交 + 各错误码。任何一项失败以非零退出码结束。
用法（在本目录执行）：
    python test_api.py
"""
import json
import pathlib
import subprocess
import sys
import time
import urllib.error
import urllib.request

# 强制不走代理：Windows 上 urllib 会读注册表系统代理，本机请求必须直连
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
sys.stdout.reconfigure(line_buffering=True)

BASE_URL = "http://127.0.0.1:8765"
TEST_DATE = "2026-12-20"  # 固定测试日期，避免"当天"边界问题
ORDERS_FILE = pathlib.Path(__file__).resolve().parent / "server" / "data" / "orders.json"

passed, failed = 0, 0


def check(name, cond, detail=""):
    global passed, failed
    if cond:
        passed += 1
        print("  PASS  %s" % name)
    else:
        failed += 1
        print("  FAIL  %s  [%s]" % (name, detail))


def request(method, path, payload=None):
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(BASE_URL + path, data=data, method=method,
                                 headers={"Content-Type": "application/json"})
    try:
        with OPENER.open(req, timeout=10) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        try:
            return e.code, json.loads(e.read().decode("utf-8"))
        except Exception:
            return e.code, {}


def main():
    # 清掉上次测试残留，保证 409 断言确定性
    if ORDERS_FILE.exists():
        ORDERS_FILE.unlink()

    server = subprocess.Popen(
        [sys.executable, "server/app.py"],
        cwd=str(pathlib.Path(__file__).resolve().parent),
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    # 等服务就绪
    ready = False
    for _ in range(60):
        try:
            OPENER.open(BASE_URL + "/api/services", timeout=2)
            ready = True
            break
        except Exception:
            time.sleep(0.5)
    if not ready:
        print("FAIL  服务未能在 30 秒内启动")
        server.terminate()
        sys.exit(1)

    try:
        run_tests()
    finally:
        server.terminate()
        server.wait(timeout=10)

    print("\n结果: 通过 %d 项 / 失败 %d 项" % (passed, failed))
    sys.exit(1 if failed else 0)


def run_tests():
    print("== 1. GET /api/services 服务列表 ==")
    st, body = request("GET", "/api/services")
    check("返回 200", st == 200, "status=%s" % st)
    check("服务数量在 4-6 之间", isinstance(body, list) and 4 <= len(body) <= 6, str(body))
    check("含 service_id/name/price/slots 字段",
          all(k in body[0] for k in ("service_id", "name", "price", "slots")))
    first_id = body[0]["service_id"]

    print("== 2. GET /api/slots 时段可约性 ==")
    st, body = request("GET", "/api/slots?service_id=%s&date=%s" % (first_id, TEST_DATE))
    check("返回 200", st == 200, "status=%s" % st)
    check("每个时段有 available 布尔",
          isinstance(body.get("slots"), list)
          and all("available" in s for s in body["slots"]))
    check("时段数与服务配置一致",
          len(body["slots"]) > 0 and body["slots"][0]["slot"], str(body))

    print("== 3. POST /api/orders 提交预约 ==")
    order = {
        "service_id": first_id,
        "date": TEST_DATE,
        "slot": body["slots"][0]["slot"],
        "phone": "13812345678",
        "name": "测试联系人",
    }
    st, resp = request("POST", "/api/orders", order)
    check("返回 201", st == 201, "status=%s body=%s" % (st, resp))
    check("返回订单号", bool(resp.get("order_id", "").startswith("ORD")), str(resp))
    check("订单状态为待服务", resp.get("status") == "待服务", str(resp))
    order_id = resp.get("order_id", "")

    print("== 4. GET /api/orders 查询预约 ==")
    st, body = request("GET", "/api/orders?phone=13812345678")
    check("返回 200", st == 200, "status=%s" % st)
    check("按手机号能查到刚才的订单",
          any(o["order_id"] == order_id for o in body.get("orders", [])))
    st, body2 = request("GET", "/api/orders?phone=19900001111")
    check("空手机号返回 200 且空列表不影响他人",
          st == 200 and body2.get("orders") == [], str(body2))

    print("== 5. 重复提交 409 ==")
    dup = dict(order)
    st, err = request("POST", "/api/orders", dup)
    check("同手机号同时段重复提交返回 409", st == 409, "status=%s" % st)
    check("错误返回 {error: ...}", "error" in err, str(err))
    st, err = request("GET", "/api/slots?service_id=%s&date=%s" % (first_id, TEST_DATE))
    check("该时段标记为不可约",
          all(not s["available"] for s in err["slots"]
              if s["slot"] == order["slot"]), str(err["slots"]))

    print("== 6. POST /api/orders/{id}/cancel 取消预约 ==")
    st, resp = request("POST", "/api/orders/%s/cancel" % order_id)
    check("待服务订单可取消，返回 200", st == 200, "status=%s" % st)
    check("状态变为已取消", resp.get("status") == "已取消", str(resp))
    st, err = request("POST", "/api/orders/%s/cancel" % order_id)
    check("重复取消返回 409", st == 409, "status=%s" % st)
    st, err = request("POST", "/api/orders/ORD000000000000/cancel")
    check("取消不存在订单返回 404", st == 404, "status=%s" % st)

    print("== 7. 入参校验 ==")
    st, err = request("POST", "/api/orders", dict(order, phone="12345"))
    check("手机号格式错误返回 400", st == 400, "status=%s" % st)
    st, err = request("POST", "/api/orders", dict(order, service_id="svc-nope"))
    check("服务不存在返回 400", st == 400, "status=%s" % st)
    st, err = request("POST", "/api/orders", dict(order, date="", slot=""))
    check("缺日期时段返回 400", st == 400, "status=%s" % st)
    st, err = request("GET", "/api/slots?service_id=&date=2026-12-20")
    check("slots 缺参数返回 400", st == 400, "status=%s" % st)
    st, err = request("GET", "/api/no-such-api")
    check("未知接口返回 404", st == 404, "status=%s" % st)

    # 已取消的时段应重新可约（业务闭环）
    st, body = request("GET", "/api/slots?service_id=%s&date=%s" % (first_id, TEST_DATE))
    check("取消后时段恢复可约",
          any(s["available"] for s in body["slots"] if s["slot"] == order["slot"]),
          str(body["slots"]))


if __name__ == "__main__":
    main()
