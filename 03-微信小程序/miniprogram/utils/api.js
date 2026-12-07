// utils/api.js — 统一请求封装（BASE_URL 可配）
//
// 演示：本机后端 127.0.0.1:8765。
// 生产：小程序正式请求只支持 https + 已备案域名，把下面换成你的域名，
//      并把 server 部署为常驻服务（FastAPI + Nginx，见 README 生产化替换点）。

const BASE_URL = "http://127.0.0.1:8765";

function request(path, method, data) {
  return new Promise((resolve, reject) => {
    wx.request({
      url: BASE_URL + path,
      method: method || "GET",
      data: data || {},
      header: { "Content-Type": "application/json" },
      success(res) {
        // 后端错误统一返回 {error: "..."} + 状态码
        if (res.statusCode >= 200 && res.statusCode < 300) {
          resolve(res.data);
        } else {
          const msg = (res.data && res.data.error) || ("请求失败(" + res.statusCode + ")");
          reject(new Error(msg));
        }
      },
      fail(err) {
        reject(new Error("网络请求失败，请确认后端服务已启动"));
      }
    });
  });
}

module.exports = {
  BASE_URL,
  getServices: () => request("/api/services", "GET"),
  getSlots: (serviceId, date) =>
    request("/api/slots?service_id=" + encodeURIComponent(serviceId) +
            "&date=" + encodeURIComponent(date), "GET"),
  createOrder: (payload) => request("/api/orders", "POST", payload),
  getOrders: (phone) =>
    request("/api/orders?phone=" + encodeURIComponent(phone || ""), "GET"),
  cancelOrder: (orderId) => request("/api/orders/" + orderId + "/cancel", "POST")
};
