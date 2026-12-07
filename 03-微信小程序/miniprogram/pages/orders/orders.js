// pages/orders — 我的预约
const api = require("../../utils/api.js");

Page({
  data: { phone: "", orders: [], loading: false },

  onShow() {
    // 从详情页下单返回后自动刷新
    if (this.data.phone) this.query();
  },

  onPhoneInput(e) { this.setData({ phone: e.detail.value }); },

  query() {
    const phone = (this.data.phone || "").trim();
    if (!/^1[3-9]\d{9}$/.test(phone)) {
      wx.showToast({ title: "请输入正确的手机号", icon: "none" });
      return;
    }
    this.setData({ loading: true });
    api.getOrders(phone)
      .then((body) => {
        this.setData({ orders: body.orders || [], loading: false });
      })
      .catch((err) => {
        this.setData({ loading: false });
        wx.showToast({ title: err.message, icon: "none" });
      });
  },

  cancel(e) {
    const orderId = e.currentTarget.dataset.id;
    wx.showModal({
      title: "取消预约",
      content: "确定取消这笔预约吗？",
      success: (res) => {
        if (!res.confirm) return;
        api.cancelOrder(orderId)
          .then(() => {
            wx.showToast({ title: "已取消", icon: "success" });
            this.query();
          })
          .catch((err) => {
            wx.showToast({ title: err.message, icon: "none" });
          });
      }
    });
  }
});
