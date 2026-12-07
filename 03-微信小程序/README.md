# 预约制上门服务 · 微信小程序 Demo

> 自研演示项目 · 可现场演示 · 不含任何真实客户数据（服务项、价格、订单均为虚构示例）。

## 一句话

一个可预约、按时段锁单、取消退款流程完整的「上门服务」小程序演示：后端只用 Python 标准库 `http.server`，小程序原生 WXML/WXSS，微信开发者工具与浏览器 H5 双通道可演示。

## 能力表

| 能力 | 实现方式 |
|---|---|
| 服务列表 | `GET /api/services`，数据源 `server/data/services.json`（5 个虚构服务项） |
| 时段可约性 | `GET /api/slots?service_id=&date=`，按已存在「待服务」订单实时计算占用 |
| 提交预约 | `POST /api/orders`，校验手机号格式、服务存在性、时段占用，生成订单号 |
| 查询预约 | `GET /api/orders?phone=`，按手机号过滤，返回全部订单倒序 |
| 取消预约 | `POST /api/orders/{id}/cancel`，仅「待服务」状态可取消，状态机锁定 |
| 重复提交防护 | 同手机号同时段已有待服务订单 → HTTP 409 + `{"error": ...}` |
| 并发安全 | `store.py` 内 `threading.Lock` 锁内检查+写入（http.server 是多线程的） |
| 数据落盘 | 订单实时写 `server/data/orders.json`（临时文件原子替换），重启不丢 |
| H5 预览 | `web/index.html` 与后端同源，浏览器即开即演示，无需小程序工具 |
| 小程序端 | 原生框架三页（列表/详情+下单/我的预约），`utils/api.js` 统一请求封装 |

## 运行步骤

```bash
cd 03-微信小程序

# 1. 起后端（仅标准库，本机 127.0.0.1:8765）
python server/app.py

# 2. H5 演示：浏览器打开（另开终端也行）
#    http://127.0.0.1:8765/      ← 即 web/index.html，选服务→选时段→填手机号→下单

# 3. 自测（另开终端）：覆盖 6 个接口 + 409 重复提交
python test_api.py

# 4. 小程序导入微信开发者工具：
#    导入目录选 miniprogram\（不是项目根目录）
#    因 BASE_URL 是 127.0.0.1，需在「详情→本地设置」勾选
#    「不校验合法域名」，手机真机调试时把 ip 换成电脑局域网 IP
```

## 接口清单

| 方法 | 路径 | 入参 | 返回示例 |
|---|---|---|---|
| GET | `/api/services` | — | `[{"service_id":"svc-drill","name":"上门钻孔开孔","price":120,...}]` |
| GET | `/api/slots` | `service_id`, `date` | `{"date":"2026-12-20","slots":[{"slot":"09:00-10:00","available":true}]}` |
| POST | `/api/orders` | `{service_id, date, slot, phone, name}` | `{"order_id":"ORD5F3A...","status":"待服务",...}`（201） |
| GET | `/api/orders` | `phone` | `{"orders":[{...}]}` |
| POST | `/api/orders/{id}/cancel` | 路径参数 | `{"order_id":"...","status":"已取消"}` |

错误统一 `{"error": "提示文案"}` + 对应状态码（400 参数错 / 404 不存在 / 409 重复或不可取消）。

## 生产化替换点

| Demo 现状 | 生产化 |
|---|---|
| `store.py` 内存 dict + JSON 落盘 | MySQL 订单表 + Redis（时段占用用 `SETNX` 分布式锁，跨进程防超卖） |
| `http.server` 单进程 | FastAPI/Uvicorn + Nginx（并发与静态资源更优） |
| 同一进程内 `threading.Lock` | Redis 分布式锁 + 事务（多实例部署时锁才真正生效） |
| 预约状态机仅两态 | 增加派单、上门签到、评价、售后状态流 |
| 小程序 `BASE_URL=http://127.0.0.1` | 上线必须改 **https 已备案域名**，并在小程序后台配置合法域名 |
| 无鉴权 | 手机号验证码登录 / 微信 `code2session`，订单按用户隔离 |
| JSON 落盘备份 | 任务队列 + 消息通知（短信/微信模板消息） |

## 合规与数据声明

- 本项目为**自研演示项目**，服务项、价格、联系人、订单全部为虚构示例数据，可现场演示，不代表任何真实商家。
- 不含真实客户手机号、地址、评价等个人信息；测试用手机号（如 13812345678）为明显无效的示例号段。
- 代码全文无任何密钥或凭据；小程序正式上线需自行申请 appid 并完成域名备案。

## 文件结构

```
03-微信小程序/
├── README.md
├── server/
│   ├── app.py            # 后端：http.server，6 路由
│   ├── store.py          # 内存 + JSON 落盘 + 锁
│   └── data/
│       ├── services.json # 虚构服务项
│       └── orders.json   # 运行时生成
├── miniprogram/          # 小程序源码（原生框架）
│   ├── app.js / app.json / app.wxss
│   ├── sitemap.json
│   ├── pages/index、detail、orders
│   └── utils/api.js      # BASE_URL 可配
├── web/index.html        # H5 演示页（与后端同源）
├── web/preview.png       # 真实下单后的截图（自测生成）
└── test_api.py           # 自测脚本：全链路断言
```
