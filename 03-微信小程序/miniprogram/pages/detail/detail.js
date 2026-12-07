// pages/detail — 服务详情 + 选时段 + 提交预约
const api = require("../../utils/api.js");

function pad(n) { return n < 10 ? "0" + n : "" + n; }

Page({
  data: {
    serviceId: "",
    service: null,
    loading: true,
    today: "",
    date: "",
    slots: [],
    slotsLoading: false,
    selectedSlot: "",
    phone: "",
    name: "",
    submitting: false
  },

  onLoad(query) {
    const d = new Date();
    const today = d.getFullYear() + "-" + pad(d.getMonth() + 1) + "-" + pad(d.getDate());
    this.setData({ serviceId: query.id || "", today, date: today });
    this.loadService();
  },

  loadService() {
    api.getServices()
      .then((list) => {
        const svc = list.find((s) => s.service_id === this.data.serviceId);
        if (!svc) {
          this.setData({ loading: false });
          wx.showToast({ title: "服务不存在", icon: "none" });
          return;
        }
        this.setData({ service: svc, loading: false });
        this.loadSlots();
      })
      .catch((err) => {
        this.setData({ loading: false });
        wx.showToast({ title: err.message, icon: "none" });
      });
  },

  loadSlots() {
    this.setData({ slotsLoading: true });
    api.getSlots(this.data.serviceId, this.data.date)
      .then((body) => {
        this.setData({
          slots: body.slots || [],
          slotsLoading: false
        });
      })
      .catch((err) => {
        this.setData({ slotsLoading: false });
        wx.showToast({ title: err.message, icon: "none" });
      });
  },

  onDateChange(e) {
    this.setData({ date: e.detail.value, selectedSlot: "" });
    this.loadSlots();
  },

  onSlotTap(e) {
    if (e.currentTarget.dataset.available === false ||
        e.currentTarget.dataset.available === "false") {
      wx.showToast({ title: "该时段已被预约", icon: "none" });
      return;
    }
    this.setData({ selectedSlot: e.currentTarget.dataset.slot });
  },

  onPhoneInput(e) { this.setData({ phone: e.detail.value }); },
  onNameInput(e) { this.setData({ name: e.detail.value }); },

  submit() {
    if (this.data.submitting) return;
    const { serviceId, date, selectedSlot, phone, name } = this.data;

    if (!selectedSlot) return wx.showToast({ title: "请选择时段", icon: "none" });
    if (!/^1[3-9]\d{9}$/.test(phone))
      return wx.showToast({ title: "手机号格式不正确", icon: "none" });
    if (!name.trim()) return wx.showToast({ title: "请填写联系人姓名", icon: "none" });

    this.setData({ submitting: true });
    api.createOrder({ service_id: serviceId, date, slot: selectedSlot, phone, name })
      .then((order) => {
        wx.showToast({ title: "预约成功 " + order.order_id, icon: "success" });
        // 重置表单，已约时段在下一次刷新时段时自动置灰
        this.setData({ selectedSlot: "", submitting: false, phone: "" });
        setTimeout(() => wx.navigateBack(), 800);
      })
      .catch((err) => {
        this.setData({ submitting: false });
        wx.showToast({ title: err.message, icon: "none" });
      });
  }
});
