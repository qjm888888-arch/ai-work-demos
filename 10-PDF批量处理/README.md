# 10-PDF批量处理 —— 批量 PDF 工具演示项目

> 派单：主Bot（claude助理）· 执行：日记Bot · 2026-12-06
> 外包高频需求对应：客户给一堆合同/发票/扫描件 PDF，要合并、拆分、加水印、抽文字、加密。

## 用法

```bat
REM 全量（合并/拆分/水印/抽文字/加密）
python pdf_batch.py --in data --out out --op all

REM 单项
python pdf_batch.py --in data --out out --op merge
python pdf_batch.py --in data --out out --op split
python pdf_batch.py --in data --out out --op watermark --text "演示水印"
python pdf_batch.py --in data --out out --op extract
python pdf_batch.py --in data --out out --op encrypt --password-env PDF_PASSWORD
```

- 加密密码只从环境变量 `PDF_PASSWORD` 读，不写死、不进日志（run.log 打码）。
- 未设 `PDF_PASSWORD` 时 `--op encrypt` 明确报错、退出码 2、不生成半成品；
  `--op all` 则跳过加密并在 run.log 记一行。
- 坏文件/加密无密码文件逐个进 `out\异常清单.csv`，整批继续，退出码仍为 0。
- 源文件只读：所有产出写 `out\`，写文件先 `.tmp` 再 `os.replace`。

## 交付目录与两轮说明

交付目录只保留 `out\`（无密码轮，合并 7 页 / split 7 个 / 异常 2 条，1.3MB）。
有密码轮不随交付保存，按需自行重跑：

```bat
PDF_PASSWORD=demo123 python pdf_batch.py --in data --out out_pw --op all
REM 有密码轮：合并 8 页（加密.pdf 解开并入）、split 8 个含 加密_p01.pdf、encrypted 5 个、异常仅坏文件 1 条
```

两轮产物分开目录生成、各自自洽，不混放在同一目录（避免「产物是密码轮、清单
是无密码轮」的矛盾态）。

## 体积约束（字体嵌入）

- 数据样例用 fitz 内置 `china-s` 字体 + `subset_fonts()`，每份 ≤48KB；
- 水印产物嵌 `msyh.ttc`（保证别的机器打开不变方框）但同样 `subset_fonts()`
  只嵌用到的字形，每份约 273KB；
- `out\合并.pdf` 实测 57KB（7 页，全部产物合计 1.3MB）。

## 生成演示数据

```bat
python make_samples.py          # 生成 data\ 下 6 个虚构 PDF
```

| 文件 | 内容 | 埋点 |
|---|---|---|
| 合同A.pdf | 3 页中文合同 | 正常多页 |
| 合同B.pdf | 2 页 | 正常多页 |
| 扫描件.pdf | 文字渲染成图片 | 无文本层 → 标「需OCR」 |
| 加密.pdf | 1 页，密码 demo123 | 未给密码进异常清单 |
| 坏文件.pdf | 约 2KB 坏字节（PDF 魔数 + 垃圾字节） | 解析异常不中断整批 |
| 横版.pdf | 页面旋转 90° | 旋转保留 |

## 自测

```bat
python test_pdf.py     # PASS 18/10（硬指标 10 条全含体积 H11/H12），连跑两遍 exit 0
```

## 设计要点（主 Bot 经验落地）

1. **pypdf 管结构，fitz 管内容**：合并/拆分/加密/书签用 pypdf；抽文字/水印/页码用 fitz。
2. **中文水印嵌字体** `C:/Windows/Fonts/msyh.ttc`（fontname=msyh），浅灰、旋转 45 度不遮正文；
   别的机器打开不变方框。
3. **加密先探测**：`is_encrypted`；有 `PDF_PASSWORD` 则解开并入（8 页用例），
   无密码跳过并进异常（7 页用例）。pypdf 打开加密件必须 decrypt 后才能取页。
4. **扫描件判定**：`get_text().strip()` < 20 字符 → 标「需OCR」，不报错。
5. **坏文件隔离**：每个文件独立 try/except，记 文件/操作/异常类型/异常信息，整批继续。
6. **CSV 带 BOM**（utf-8-sig），Excel 打开不乱码；文本文件 UTF-8。
7. **幂等**：连跑两遍合并页数/split 文件数/CSV 行数一致；split 文件名补零（p01）便于排序。
8. **页码**「第 N / M 页」从 1 开始，M 为当前文档页数。
9. 全程不联网、不装新包（本机 pypdf 6.14.2 + PyMuPDF 1.28.2 现成）。

> 自研演示项目 · 样例 PDF（KB 级）可现场演示，五操作全链路。

## 测试

    python test_pdf.py

自测 18 项全绿：合并页数、拆分、水印、抽文字、加密往返，或 KB 级体积断言。

## 依赖

Python 3.10+；pypdf（结构）+ pymupdf（内容/字体）。pip install pypdf pymupdf

## 生产化替换点

- 样例语料 → 客户真实文档目录（加密件 decrypt 门已在）
- 单体流水线 → 操作级 multiprocessing（IO 已隔离）
