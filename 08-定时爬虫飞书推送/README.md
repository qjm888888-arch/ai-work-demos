# 08-定时爬虫 + 飞书推送 · 定时采集演示项目

> 🔴 **本目录为自研演示项目**：数据源是公开练习站 books.toscrape.com（允许爬、
> 结构稳定），无真实客户数据；webhook 用本地 mock 测试，生产接入需自备群机器人。

「每天自动抓某站更新，有新的就发飞书群」——成品可挂 Windows 计划任务长期跑：
`python crawler.py --once`（一次一条，配合 schtasks 每天跑）**或** `--loop` 常驻。

## 运行

```bat
python crawler.py --once                      :: 抓一轮（默认 3 页）
python crawler.py --once --dry-run            :: 只抓不发，打印将推送的卡片
python crawler.py --once --out out --db out\state.db
python crawler.py --loop --interval 3600      :: 常驻轮询（单实例锁全程持有）
python test_crawler.py                        :: 自测 10 项全绿
```

| 参数 | 默认 | 说明 |
| --- | --- | --- |
| `--base-url` | `https://books.toscrape.com/catalogue/` | 站点根（localhost 测试时用本地夹具服务） |
| `--pages` | 3 | 单轮页数上限（防跑飞） |
| `--db` / `--out` | `out\state.db` / `out` | SQLite 与日志目录 |
| `--always-notify` | 关 | 空轮也推送（默认空轮不打扰） |
| `FEISHU_WEBHOOK_URL` | 环境变量 | webhook 地址**只从环境变量读**，代码/日志/产物均不落盘 |

## 结构

```
crawler.py   CLI（--once/--loop/--dry-run/--always-notify）+ 单实例锁 + run.log
fetch.py     抓取：UA 标识、请求间隔>=1s、超时、指数退避重试最多 3 次
parse.py     列表页解析（书名/价格/评分/详情页链接）；单条坏卡片只 warn 不中断
store.py     SQLite WAL 去重/增量；key=详情页 URL，content_hash=标题+价格+评分规范化哈希
notify.py    飞书卡片推送：先判 HTTP 再判 body；code!=0 即失败（含 9499 限流退避）
fixtures\    page1-3.html 真实页面离线夹具（测试只读夹具，全程只连 127.0.0.1）
out\         state.db（去重库）/ run.log（每轮一行）
```

## 主Bot 10 条经验的落地

| 经验 | 落地 |
| --- | --- |
| 1 测试不碰外网 | 本地 `http.server` 供夹具页 + 本地 webhook mock；10 项断言不含任何外网请求 |
| 2 去重键稳定 | key=详情页 URL；content_hash 只哈希「规范化标题+价格+评分」，不哈整页 HTML |
| 3 状态落 SQLite WAL | `PRAGMA journal_mode=WAL`；写事务 `with conn:`；不重写 JSON |
| 4 webhook 密钥只走环境变量 | 代码 grep 不到完整 URL；日志打码只留后 6 位（test 8 断言） |
| 5 先判 HTTP 再判 body | `{"code":0}` 才算成功；9499 限流走退避重试，不误判成功（test 6） |
| 6 单实例锁 | `out\crawler.lock` 写 PID + tasklist 判活；陈旧锁自动清理；**不 kill 别人**；重复启动退出码 3（test 7） |
| 7 计划任务友好 | `--once` 跑完必退、退出码 0/非 0 明确；stdout 每轮一行摘要 |
| 8 限速与礼貌 | 请求间隔 >=1s、UA 带联系方式占位、单轮页数上限 |
| 9 推送内容可回查 | 卡片每条带 key（URL）+ first_seen；超 5 条写「另有 N 条见 state.db」 |
| 10 空轮不打扰 | new=0 且 updated=0 默认不推送（`--always-notify` 可强发） |

## 自测口径（test_crawler.py，10 项）

1. 首轮夹具 20 条 → new=20，推送 1 次；
2. 二轮同夹具 → unchanged=20，**推送 0 次**；
3. 改 2 条价格 → updated=2，推送 1 次且卡片含这 2 条；
4. 插 1 条坏卡片 → 整轮仍成功，parse_errors=1；
5. webhook 先 500 后 200 → 最终成功，重试记录 1 次；
6. webhook 返回 `{"code":9499}` → 判失败并按重试策略处理，不误报成功；
7. 持锁实例在跑时，第二个 `--once` 退出码 3 且日志含 already running；
8. 代码与产物全文 grep 不到完整 webhook URL / `cli_` / `secret` / `password`；
9. 测试全程只连 127.0.0.1；
10. tempfile.mkdtemp 隔离，不污染项目 `out\`。

真实站演示（2026-12-06）：首轮 new=60 → 二轮 unchanged=60 空轮不推送；
`--dry-run` 可打印卡片而不发送。

## 局限

- 飞书真实 webhook 需自备群机器人Secret（走环境变量），本机未配置时推送按设计失败并记日志；
- 单进程单站点；多站点/多群需外层编排（计划任务多实例各自不同 --base-url）；
- 详情页只登记链接不抓正文（增量监控足够的场景）；要抓正文加一层 fetch 即可。

## 生产化替换点

| 演示版 | 生产版 |
| --- | --- |
| books.toscrape 练习站 | 目标客户站点（遵守其 robots/条款） |
| stdout + run.log | 计划任务重定向 + 告警通道（推送失败即告警） |
| 单机 SQLite | 团队共享时换 Postgres（表结构不变） |
| --loop 常驻 | schtasks /hourly 或 systemd timer 跑 --once 更稳（崩溃自愈） |
