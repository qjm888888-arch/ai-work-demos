# ai-work-demos · Python 自动化演示作品集

[![tests](https://github.com/qjm888888-arch/ai-work-demos/actions/workflows/tests.yml/badge.svg)](https://github.com/qjm888888-arch/ai-work-demos/actions/workflows/tests.yml)

> 自研演示项目 · 数据全部虚构或来自公开练习站 · 无真实客户数据 · MIT 许可

9 个可现场演示的 Python 自动化项目，覆盖数据采集、文档问答、小程序、OCR、
视频批处理、Excel 对账、看板、定时推送、PDF 处理九类外包高频需求。每个目录
都有源码、README 与自测脚本，交付前自测全绿。

## 能力总览

| # | 方向 | 技术点 | 自测 | 目录 |
|---|---|---|---|---|
| 01 | 数据采集 | 两级抓取 · 重试退避 · 限速 · 断点续跑 · 离线回放 | `python scraper.py --offline` | [01-数据采集](01-数据采集/README.md) |
| 02 | 文档问答 | 语料切块索引 · 相似度问答 · HTML 报告 | `python rag.py --demo` | [02-RAG文档问答](02-RAG文档问答/README.md) |
| 03 | 微信小程序 | 预约下单后端（纯标准库）+ 小程序前端 | `python test_api.py`（25 项） | [03-微信小程序](03-微信小程序/README.md) |
| 04 | 批量 OCR | easyocr 识别 · 五字段抽取 · 校验去重 · Excel 台账 | `python test_pipeline.py` | [04-批量OCR台账](04-批量OCR台账/README.md) |
| 05 | 视频批处理 | 转码 · 切片 · 封面 · 硬字幕 · 批量改名 | `python test_batch.py` | [05-视频批处理](05-视频批处理/README.md) |
| 06 | Excel 对账 | 脏表清洗 · 两表对账 · 差异清单 | `python test_reconcile.py`（40 项） | [06-Excel清洗对账](06-Excel清洗对账/README.md) |
| 07 | 数据看板 | 单文件离线 HTML 看板，双击即开 | `python test_dashboard.py`（14 项） | [07-数据看板](07-数据看板/README.md) |
| 08 | 定时推送 | 抓取更新 · 增量判定 · 群通知 · 计划任务 | `python test_crawler.py`（10 项） | [08-定时爬虫飞书推送](08-定时爬虫飞书推送/README.md) |
| 10 | PDF 处理 | 合并 · 拆分 · 水印 · 抽文字 · 加密 | `python test_pdf.py`（18 项） | [10-PDF批量处理](10-PDF批量处理/README.md) |

## 产物截图

| 01 数据采集 | 02 RAG 问答 |
|---|---|
| ![数据采集](docs/screenshots/01-数据采集.png) | ![RAG 问答](docs/screenshots/02-RAG报告.png) |

| 03 小程序 | 04 OCR 台账 |
|---|---|
| ![小程序](docs/screenshots/03-小程序-服务页.png) | ![OCR 台账](docs/screenshots/04-OCR台账.png) |

| 05 视频批处理 | 06 Excel 对账 |
|---|---|
| ![视频批处理](docs/screenshots/05-视频批处理-封面.png) | ![Excel 对账](docs/screenshots/06-Excel对账.png) |

| 07 数据看板 | 08 爬虫推送 |
|---|---|
| ![数据看板](docs/screenshots/07-数据看板.png) | ![爬虫推送](docs/screenshots/08-爬虫推送卡片.png) |

## 怎么跑

从仓库根目录，每个 demo 一行命令（重依赖已注明）：

```bash
python 01-数据采集/scraper.py --offline          # 01 断网夹具模式
python 02-RAG文档问答/rag.py --demo               # 02 生成问答报告
python 03-微信小程序/test_api.py                  # 03 后端接口自测
python 04-批量OCR台账/test_pipeline.py            # 04 ⚠ 需 easyocr（本地跑）
python 05-视频批处理/test_batch.py                # 05 ⚠ 需 ffmpeg（本地跑）
python 06-Excel清洗对账/test_reconcile.py         # 06 两遍端到端对账自测
python 07-数据看板/test_dashboard.py              # 07 看板数据断言自测
python 08-定时爬虫飞书推送/test_crawler.py        # 08 抓取 + mock 推送自测
python 10-PDF批量处理/test_pdf.py                 # 10 五操作全链路自测
```

重依赖安装（仅 04/05 演示需要）：

```bash
pip install easyocr        # 04 OCR（模型首次下载后离线可用）
# 05 需要系统安装 ffmpeg 并加入 PATH
```

CI（`.github/workflows/tests.yml`）只跑轻量 7 项：01/02/03/06/07/08/10，
避免 easyocr / ffmpeg 让徽章长期红；04/05 按上表本地跑。

## 在线演示

GitHub Pages 从 `/docs` 发布（推送后在 Settings → Pages 选Deploy from a branch → main / `/docs`）：

- 落地页：<https://qjm888888-arch.github.io/ai-work-demos/>
- 数据看板（单文件静态，双击即开）：[docs/demo/07-dashboard.html](docs/demo/07-dashboard.html)
- RAG 问答报告：[docs/demo/02-rag-report.html](docs/demo/02-rag-report.html)

需要后端的 demo（03）不做在线演示，截图 + 本地命令即可。

## 说明

- **自研演示项目**：全部代码为演示编写，数据虚构或来自公开练习站
  （books.toscrape.com 等公开允许抓取站点）；无真实客户、真实成交、真实评价。
- **MIT 许可**：见 [LICENSE](LICENSE)；数据与素材声明见 [NOTICE](NOTICE)。
- **CI 状态**：push / pull_request 触发，轻量 7 项自测。
- 扫描二维码或打开落地页可看全部 9 个 demo 的产物截图。
