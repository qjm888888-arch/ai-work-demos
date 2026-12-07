# -*- coding: utf-8 -*-
"""jobs.py — 单个视频的处理流水：转码 → 烧字幕 → 切片 → 封面 → 改名

顺序：字幕在切片前烧入全片（先统一转码+烧字幕，再切片），
保证每段切片都带字幕、封面取自自带字幕的成片；SRT 时间轴无需偏移。
"""
import pathlib
import shutil
import subprocess
import time

FFMPEG = "ffmpeg"

PROFILES = {
    # profile: (宽, 高) —— 统一 H.264 + AAC + 30fps + faststart
    "vertical": (1080, 1920),
    "square": (1080, 1080),
    "source": (640, 360),     # 保持素材原始尺寸
}


def _run(cmd):
    t0 = time.time()
    try:
        r = subprocess.run(cmd, capture_output=True, text=True,
                           encoding="utf-8", errors="replace")
        ok = r.returncode == 0
        return ok, (r.stderr.strip()[-400:] if not ok else ""), \
            round(time.time() - t0, 2)
    except Exception as e:
        return False, "spawn 异常: %s" % e, round(time.time() - t0, 2)


def _probe_duration(path):
    r = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", str(path)],
        capture_output=True, text=True, encoding="utf-8", errors="replace")
    try:
        return float(r.stdout.strip())
    except ValueError:
        return None


def _escape_srt(path):
    """subtitles= 滤镜参数的 Windows 路径转义。"""
    p = str(path).replace("\\", "/").replace(":", "\\:")
    return p.replace("'", "\\'").replace(",", "\\,")


def process_video(src, out_dir, profile="vertical", slice_sec=15,
                  do_cover=True, do_subtitle=True, do_rename=True,
                  today="20261206"):
    """处理一个视频。返回 {"segments": [...], "error": str|None, "seconds": float}。

    segments: 最终改名后的段文件列表（含封面路径）；error 非 None 时整段失败。
    """
    t_all = time.time()
    commands = []
    w, h = PROFILES[profile]
    stem = src.stem
    srt = src.with_suffix(".srt")
    has_srt = do_subtitle and srt.exists()

    # 1) 转码（竖屏/方形按比例缩小后黑边补齐）
    work = out_dir / (stem + "_work.mp4")
    vf = ("scale=%d:%d:force_original_aspect_ratio=decrease,"
          "pad=%d:%d:(ow-iw)/2:(oh-ih)/2:black" % (w, h, w, h))
    cmd = [FFMPEG, "-y", "-i", str(src), "-vf", vf,
           "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
           "-r", "30", "-g", "30",                  # 1 秒一个关键帧，
                                                   # 保证 segment 切段边界准
           "-c:a", "aac", "-b:a", "96k",
           "-movflags", "+faststart", str(work)]
    ok, err, dur = _run(cmd)
    commands.append(" ".join(cmd[:8]) + " ...")
    if not ok:
        return {"segments": [], "error": "转码失败: %s" % err, "seconds": dur, "commands": commands}

    # 2) 烧字幕（有 SRT 才烧；缺 SRT 不烧、不报错）
    if has_srt:
        burned = out_dir / (stem + "_burn.mp4")
        cmd = [FFMPEG, "-y", "-i", str(work),
               "-vf", "subtitles=filename='%s'" % _escape_srt(srt),
               "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
               "-r", "30", "-g", "30", "-c:a", "copy", "-movflags", "+faststart",
               str(burned)]
        ok, err, dur = _run(cmd)
        commands.append(" ".join(cmd[:8]) + " ...")
        if not ok:
            return {"segments": [], "error": "烧字幕失败: %s" % err,
                    "seconds": dur, "commands": commands}
        shutil.move(str(burned), str(work))       # 用烧好的替换工作文件

    # 3) 切片：逐段 -ss/-t 重编码（时长严格 = slice_sec，误差 0；segment muxer
    #    的 copy 模式会在关键帧上切，实测跳帧导致 16.02s 超容差，弃用）
    seg_dir = out_dir / stem
    seg_dir.mkdir(exist_ok=True)
    total = _probe_duration(work) or slice_sec * 2
    n_seg = max(1, int(round(total / slice_sec)))
    for i in range(n_seg):
        start = i * slice_sec
        cmd = [FFMPEG, "-y", "-ss", str(start), "-i", str(work),
               "-t", str(slice_sec), "-vf", vf,
               "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
               "-r", "30", "-g", "30", "-c:a", "aac", "-b:a", "96k",
               "-movflags", "+faststart",
               str(seg_dir / (stem + "_%02d.mp4" % (i + 1)))]
        ok, err, dur = _run(cmd)
        commands.append(" ".join(cmd[:8]) + " ...")
        if not ok:
            return {"segments": [], "error": "切片失败: %s" % err,
                    "seconds": dur, "commands": commands}

    # 4) 封面：每段第 1 秒帧 → 原名_01.jpg（保留原名，5 改名时再统一处理）
    segs = sorted(seg_dir.glob(stem + "_*.mp4"))
    covers = {}
    if do_cover:
        for seg in segs:
            cover = seg.with_suffix(".jpg")
            cmd = [FFMPEG, "-y", "-ss", "1", "-i", str(seg),
                   "-frames:v", "1", "-q:v", "2", str(cover)]
            ok, err, _ = _run(cmd)
            commands.append(" ".join(cmd[:8]) + " ...")
            covers[seg.name] = cover if ok else None

    # 5) 改名：日期_序号_原文件名，冲突自动加后缀；封面同步改名
    renamed = []
    for i, seg in enumerate(segs, 1):
        base = "%s_%02d_%s" % (today, i, stem)
        dst = out_dir / (base + ".mp4")
        n = 2
        while dst.exists():
            dst = out_dir / ("%s_%d.mp4" % (base, n))
            n += 1
        shutil.move(str(seg), str(dst))
        csrc = covers.get(seg.name)
        if csrc and csrc.exists():
            cdst = dst.with_suffix(".jpg")
            if cdst.exists():
                m = 2
                while cdst.exists():
                    cdst = out_dir / ("%s_%d.jpg" % (dst.stem, m))
                    m += 1
            shutil.move(str(csrc), str(cdst))
        renamed.append(dst)

    work.unlink(missing_ok=True)             # 清理中转文件
    seg_dir.rmdir()                          # 段已全部移出，目录可删
    return {"segments": renamed, "error": None, "commands": commands,
            "seconds": round(time.time() - t_all, 2)}
