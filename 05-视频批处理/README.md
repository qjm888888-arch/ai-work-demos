# 05-视频批处理 · 演示项目

> 🔴 **本目录全部为自研演示项目**：素材由 ffmpeg `lavfi`（testsrc2 + 正弦波）合成生成，
> 无任何真实视频、无真实客户/成交/评价，仅供功能演示。

「批量视频处理」工具：统一转码 → 按秒切片 → 抽封面 → 烧 SRT 硬字幕 → 批量改名，
对应外包里最常见的「几百条素材统一规格、批量出片」需求。

## 运行

```bat
python make_samples.py          :: 用 lavfi 生成 3 段 30 秒合成素材 + SRT（仅演示用）
python batch.py --input in --out out --profile vertical --slice 15 --cover --subtitle --rename --workers 2
python test_batch.py            :: 自测：ffprobe 全量校验，全绿才算完成
```

参数说明：

| 参数 | 默认 | 说明 |
| --- | --- | --- |
| `--profile` | `vertical` | `vertical`=1080x1920 / `square`=1080x1080 / `source`=保持素材原始尺寸 |
| `--slice` | `15` | 切片秒数，段名 `原名_01.mp4` 递增 |
| `--cover` | 关 | 每段抽第 1 秒帧存 `原名_01.jpg` |
| `--subtitle` | 关 | 烧同名 `.srt` 硬字幕；缺 SRT 的视频不烧、不报错 |
| `--rename` | 关 | 按 `日期_序号_原文件名` 重命名，冲突自动加 `_2` 后缀 |
| `--workers` | `2` | 并发数，上限 4 |
| `--clean` | 关 | 处理前清空输出目录旧产物，重跑不累加 |

## 流水线（jobs.py，单个视频）

```
source.mp4 ─▶ 1 转码(统一 H.264+AAC+30fps+faststart，黑边补齐)
            ─▶ 2 烧字幕(同名 .srt；缺 SRT 跳过)
            ─▶ 3 切片(--slice 秒，segment muxer)
            ─▶ 4 封面(每段第 1 秒帧)
            ─▶ 5 改名(日期_序号_原文件名，冲突加后缀)
```

技术要点：

- **转码**：`-g 30`（1 秒一个关键帧）保证 segment 切段边界精确，时长误差 ≤ 0.3 秒
- **切片**：`-f segment -segment_time N -reset_timestamps 1`，`-c copy` 无损
- **烧字幕**：`subtitles=filename=...` 滤镜，Windows 中文路径做转义（`\`→`/`、`:`→`\:`、`'`、`,`）
- **并发**：进程池默认 2、上限 4；单个视频失败捕获 stderr 尾部写进 `run.log`，
  不中断整批
- **中文路径**：ffmpeg 滤镜参数与本机中文路径均实测可跑

## 产物（out\）

- `20261206_01_src_001.mp4` … 改名后的段文件（H.264，1080x1920，30fps，faststart）
- `20261206_01_src_001.jpg` … 每段封面
- `run.log`：每段耗时与结果

## 自测口径（test_batch.py）

- 输入 3 段 → 输出 6 段（每段切 2 片）
- ffprobe 逐段校验：编码 h264、分辨率 1080x1920、时长 ∈ 15±0.3s
- 封面 6 张存在且非空
- 烧字幕验证：有字幕版 vs 无字幕版同时间轴抽帧，底部字幕区像素差 > 8（硬字幕确实烧入）
- run.log 有每段耗时与命令

## 生产化替换点

| 演示版 | 生产版 |
| --- | --- |
| CPU libx264 veryfast | NVENC/QSV/AMF 硬件编码（`-c:v h264_nvenc`），同机 10 倍吞吐 |
| 进程池并发 ≤4 | 任务队列（Celery/RabbitMQ）+ worker 集群，按机器核数伸缩 |
| 全量重跑 | 断点续跑：manifest 记已完成的段，失败段单独重试 |
| 本地磁盘 out\ | 对象存储（S3/OSS），产物直传 CDN，转码完成回调通知 |
| lavfi 测试素材 | 真实素材接入：素材库对接、QC 抽帧审核、软删除水印 |
