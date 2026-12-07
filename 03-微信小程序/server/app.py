# -*- coding: utf-8 -*-
"""app.py — 预约制上门服务 后端（仅标准库 http.server）

监听 127.0.0.1:8765。只用 http.server / json / urllib，无任何第三方依赖。

路由：
  GET  /api/services              服务列表
  GET  /api/slots?service_id=&date=  时段可约性
  POST /api/orders                提交预约
  GET  /api/orders?phone=         查询预约
  POST /api/orders/{id}/cancel    取消预约
"""
import json
import pathlib
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import store

HOST, PORT = "127.0.0.1", 8765
WEB_DIR = pathlib.Path(__file__).resolve().parent.parent / "web"
MAX_BODY = 8 * 1024


class Handler(BaseHTTPRequestHandler):
    server_version = "BookingDemo/1.0"

    # ---------- 工具 ----------
    def _send_json(self, obj, status=200):
        body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_error(self, status, msg):
        self._send_json({"error": msg}, status=status)

    def _read_json_body(self):
        length = int(self.headers.get("Content-Length", 0))
        if length <= 0 or length > MAX_BODY:
            raise ValueError("请求体为空或过大")
        raw = self.rfile.read(length)
        return json.loads(raw.decode("utf-8"))

    def log_message(self, fmt, *args):  # 精简访问日志
        print("[%s] %s" % (self.log_date_time_string(), fmt % args))

    # ---------- 路由 ----------
    def do_GET(self):
        parsed = urlparse(self.path)
        if parsed.path == "/" or parsed.path == "/index.html":
            self._serve_index()
            return
        if parsed.path == "/api/services":
            self._send_json(store.load_services())
            return
        if parsed.path == "/api/slots":
            qs = parse_qs(parsed.query)
            service_id = qs.get("service_id", [""])[0]
            date = qs.get("date", [""])[0]
            if not service_id or not date:
                self._send_error(400, "缺少 service_id 或 date 参数")
                return
            slots, err = store.slots_for(service_id, date)
            if err:
                self._send_error(404, err)
                return
            self._send_json({"date": date, "slots": slots})
            return
        if parsed.path == "/api/orders":
            qs = parse_qs(parsed.query)
            phone = qs.get("phone", [""])[0]
            self._send_json({"orders": store.list_orders(phone)})
            return
        self._send_error(404, "接口不存在")

    def do_POST(self):
        parsed = urlparse(self.path)
        parts = [p for p in parsed.path.strip("/").split("/") if p]
        if parts == ["api", "orders"]:
            try:
                payload = self._read_json_body()
            except (ValueError, json.JSONDecodeError):
                self._send_error(400, "请求体不是合法 JSON")
                return
            order, err, status = store.create_order(payload)
            if err:
                self._send_error(status, err)
                return
            self._send_json(order, status=status)
            return
        if len(parts) == 4 and parts[0] == "api" and parts[1] == "orders" \
                and parts[3] == "cancel":
            order, err, status = store.cancel_order(parts[2])
            if err:
                self._send_error(status, err)
                return
            self._send_json(order, status=status)
            return
        self._send_error(404, "接口不存在")

    def _serve_index(self):
        index = WEB_DIR / "index.html"
        if not index.exists():
            self._send_error(404, "web/index.html 不存在")
            return
        body = index.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def main():
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    print("预约服务后端已启动: http://%s:%d  (Ctrl+C 停止)" % (HOST, PORT))
    print("H5 演示页: http://%s:%d/" % (HOST, PORT))
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n服务已停止")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
