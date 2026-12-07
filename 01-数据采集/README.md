# 公开站点数据采集器（演示项目）

> 自研演示项目 · 目标站点为官方爬虫练习站 `books.toscrape.com`，公开允许抓取，不涉及任何客户数据。

## 一句话

从 50 个列表页抓 1000 条商品，再进详情页补 UPC、分类、评论数，最后导出 CSV + 带格式的 Excel。
断点续跑、失败重试、限速、去重、离线回放都做了。

## 演示的能力

| 能力 | 说明 |
|---|---|
| 两级抓取 | 列表页翻页 + 详情页字段提取 |
| 重试 | 失败按 2/4/8 秒指数退避，最多 3 次 |
| 限速 | 每次请求间隔 0.25 秒，不做压测式抓取 |
| 断点续跑 | `data/checkpoint.json` 记录已完成页，中断后重跑自动跳过 |
| 去重 | 按商品 URL + UPC 双键去重 |
| 离线回放 | `--offline` 用 `fixtures/` 里的 HTML 跑通，断网也能演示 |
| 导出 | CSV（UTF-8 BOM，Excel 不乱码）+ XLSX（表头样式/列宽/冻结首行/自动筛选） |
| 日志 | `data/scraper.log`，每页、每 10 条详情都有进度 |

## 运行

```bash
cd 01-数据采集

# 完整演示：50 页列表 + 前 100 本详情
python scraper.py

# 快速试跑
python scraper.py --pages 3 --detail 20

# 全部 1000 本都抓详情（约 8-10 分钟）
python scraper.py --detail all

# 断点续跑：直接再跑一次，已完成的页会跳过
python scraper.py

# 离线夹具模式
python scraper.py --offline --pages 1 --detail 3
```

## 输出

```
data/
├── books.xlsx     # 带格式的 Excel
├── books.csv      # UTF-8 BOM CSV
├── checkpoint.json
└── scraper.log
```

## 断点续跑怎么验证

1. 跑 `--pages 10 --detail 0`，然后 Ctrl+C 中断；
2. 再跑一次，日志里会出现「第 N 页已完成，跳过（断点续跑）」；
3. 最终结果不会重复。

## 合规声明

- 只采集公开可访问的页面；
- 不绕过登录、验证码、付费墙；
- 默认限速 0.25 秒/请求，客户可自行调低；
- 演示站点本身即公开的爬虫练习站。

## 生产化路线

1. 动态页面：接 Playwright，处理滚动加载、登录态、验证码（人工介入）
2. 反爬：代理池、UA/指纹轮换、请求签名；但先谈合规，不做破解
3. 调度：APScheduler / 任务队列，失败重试与告警
4. 存储：SQLite → PostgreSQL，增量更新按主键 upsert
5. 监控：每任务成功率、耗时、异常样本留存

## 测试

    python scraper.py --offline --pages 1 --detail 1

离线夹具模式自测通过：fixtures 全量回放、导出 CSV/XLSX 零失败。

## 依赖

Python 3.10+；第三方仅 requests，其余标准库。pip install requests

## 生产化替换点

- checkpoint 落盘 → 分布式任务队列（断点续跑语义保留）
- 限速/重试 → 接入代理池与站点 robots 合规检查