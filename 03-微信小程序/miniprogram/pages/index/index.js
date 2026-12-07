// pages/index — 服务列表
const api = require("../../utils/api.js");

Page({
  data: { services: [], loading: true },

  onLoad() {
    api.getServices()
      .then((services) => {
        this.setData({ services, loading: false });
      })
      .catch((err) => {
        this.setData({ loading: false });
        wx.showToast({ title: err.message, icon: "none" });
      });
  },

  goDetail(e) {
    wx.navigateTo({ url: "/pages/detail/detail?id=" + e.currentTarget.dataset.id });
  }
});
