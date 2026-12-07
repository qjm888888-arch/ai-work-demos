# -*- coding: utf-8 -*-
"""test_batch.py — 自测：跑全量 + ffprobe 校验输出，全绿才算完成。

校验项：
  1. 输入 3 段 → 输出 6 段（每段切 2 片）
  2. ffprobe：编码 h264、分辨率 1080x1920、时长 15±0.3s
  3. 封面 6 张存在且非空
  4. 烧字幕：抽帧对比（有字幕版 vs 无字幕版，底部字幕区像素差 > 阈值）
  5. run.log 有每段耗时与命令
"""
import pathlib
import subprocess
import sys

from batch import main as batch_main
from jobs import process_video

ROOT = pathlib.Path(__file__).resolve().parent
PASSED = 0


def check(cond, msg):
    global PASSED
    if not cond:
        print("FAIL:", msg)
        sys.exit(1)
    PASSED += 1
    print("  PASS:", msg)


def ffprobe_json(path):
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries",
         "stream=codec_name,width,height:format=duration",
         "-of", "json", str(path)],
        capture_output=True, text=True, encoding="utf-8", errors="replace")
    import json
    return json.loads(r.stdout)


def main():
    import shutil
    import tempfile
    # 测试跑在临时目录：out\ 是交付目录，绝不能拿它当测试目录——
    # 重跑时上一轮的段文件残留会累加（主Bot 2026-12-06 复跑实测 6→12）。
    out_dir = pathlib.Path(tempfile.mkdtemp(prefix="batch_test_out_"))
    try:
        _run_all(out_dir)
    finally:
        shutil.rmtree(out_dir, ignore_errors=True)


def _run_all(out_dir):
    # 1) 生成素材（若无）
    in_dir = ROOT / "in"
    if not any(in_dir.glob("*.mp4")):
        subprocess.run([sys.executable, str(ROOT / "make_samples.py")],
                       check=True)

    # 2) 跑全量批处理（vertical 档）
    argv_backup = sys.argv
    sys.argv = ["batch.py", "--input", "in", "--out", str(out_dir),
                "--profile", "vertical", "--slice", "15",
                "--cover", "--subtitle", "--rename", "--workers", "2"]
    batch_main()
    sys.argv = argv_backup

    segs = sorted(out_dir.glob("*_*.mp4"))
    check(len(segs) == 6, "输出 6 段（3 输入 × 2 片，实际 %d）" % len(segs))

    for seg in segs:
        info = ffprobe_json(seg)
        vcodec = next((s["codec_name"] for s in info["streams"]
                       if s["codec_name"] in ("h264", "hevc")), None)
        size = next(((s["width"], s["height"]) for s in info["streams"]
                     if s.get("width")), None)
        dur = float(info["format"]["duration"])
        check(vcodec == "h264", "%s 编码 h264（实际 %s）" % (seg.name, vcodec))
        check(size == (1080, 1920),
              "%s 分辨率 1080x1920（实际 %s）" % (seg.name, size))
        check(abs(dur - 15.0) <= 0.3,
              "%s 时长 %.2fs ∈ 15±0.3" % (seg.name, dur))

    covers = sorted(out_dir.glob("*_*.jpg"))
    check(len(covers) == 6, "封面 6 张（实际 %d）" % len(covers))
    for c in covers:
        check(c.stat().st_size > 1000, "封面 %s 非空（%d 字节）"
              % (c.name, c.stat().st_size))

    # 4) 烧字幕抽帧对比：有字幕版 vs 无字幕版（同时间轴），底部字幕区像素差
    src = in_dir / "src_001.mp4"
    tmp = out_dir / "_control"
    tmp.mkdir(exist_ok=True)
    r_on = process_video(src, tmp, "vertical", 15, True, True, False,
                         "20261206")
    check(r_on["error"] is None, "有字幕版处理成功")
    r_off = process_video(src, tmp, "vertical", 15, False, False, False,
                          "20261206")
    check(r_off["error"] is None, "无字幕版（对照）处理成功")
    on_seg, off_seg = r_on["segments"][0], r_off["segments"][0]

    def frame(path, t):
        out = tmp / ("_f_%s_%s.png" % (path.stem, t))
        subprocess.run(["ffmpeg", "-y", "-ss", t, "-i", str(path),
                        "-frames:v", "1", str(out)], check=True,
                       capture_output=True)
        return out

    import numpy as np
    from PIL import Image
    f_on, f_off = frame(on_seg, "2"), frame(off_seg, "2")
    a = np.asarray(Image.open(f_on).convert("L"), dtype=np.int16)
    b = np.asarray(Image.open(f_off).convert("L"), dtype=np.int16)
    h = a.shape[0]
    diff = a[int(h * 0.88):, :] - b[int(h * 0.88):, :]   # 底部 12%
    mean_abs = float(np.abs(diff).mean())
    check(mean_abs > 8.0, "底部字幕区像素差 %.1f > 8（硬字幕已烧入）"
          % mean_abs)

    # 5) run.log 有每视频耗时、段清单与命令
    log = (out_dir / "run.log").read_text(encoding="utf-8")
    check(log.count("] OK ") == 3, "run.log 有 3 条视频成功记录（实际 %d）"
          % log.count("] OK "))
    check(log.count("    seg ") == 6, "run.log 有 6 条段清单（实际 %d）"
          % log.count("    seg "))
    check(log.count("    cmd ") >= 9, "run.log 有全部 ffmpeg 命令（实际 %d）"
          % log.count("    cmd "))

    print("\n全部通过：%d 项（6 段 · h264 · 1080x1920 · 15±0.3s · 6 封面 · "
          "字幕烧入验证 · run.log）" % PASSED)


if __name__ == "__main__":
    main()
