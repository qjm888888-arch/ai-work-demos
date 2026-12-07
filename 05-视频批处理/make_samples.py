# -*- coding: utf-8 -*-
"""make_samples.py — 用 ffmpeg lavfi 生成 3 段 30 秒测试视频 + 每段一份 SRT。

全部为合成素材（testsrc2 + 正弦波），不碰任何真实视频。
"""
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent
IN = ROOT / "in"
FFMPEG = "ffmpeg"


def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8",
                       errors="replace")
    if r.returncode != 0:
        print(r.stderr[-2000:])
        raise SystemExit("ffmpeg 失败: %s" % " ".join(cmd[:6]) + " ...")


def make_video(name, color, freq):
    """testsrc2 640x360 30fps 30 秒 + 正弦音频。"""
    out = IN / name
    cmd = [
        FFMPEG, "-y",
        "-f", "lavfi", "-i", "testsrc2=size=640x360:rate=30:duration=30",
        "-f", "lavfi", "-i", "sine=frequency=%d:sample_rate=44100:duration=30" % freq,
        "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "96k",
        str(out),
    ]
    run(cmd)
    srt = out.with_suffix(".srt")
    cues = [
        (0, 6, "演示字幕 1：本段为合成测试素材"),
        (7, 13, "演示字幕 2：全部由 lavfi 生成，无真实内容"),
        (14, 20, "演示字幕 3：用于验证硬字幕烧入"),
        (21, 27, "演示字幕 4：非真实数据，请勿外传"),
        (28, 30, "演示字幕 5：结束"),
    ]
    lines = []
    for i, (a, b, text) in enumerate(cues, 1):
        lines.append(str(i))
        lines.append("%02d:%02d:%02d,%03d --> %02d:%02d:%02d,%03d"
                     % (a // 3600, a % 3600 // 60, a % 60, 0,
                        b // 3600, b % 3600 // 60, b % 60, 0))
        lines.append(text)
        lines.append("")
    srt.write_text("\n".join(lines), encoding="utf-8")
    print("生成", out.name, "+ .srt")


def main():
    IN.mkdir(exist_ok=True)
    for i, (color, freq) in enumerate([("red", 440), ("green", 523),
                                      ("blue", 659)], 1):
        make_video("src_%03d.mp4" % i, color, freq)
    print("共 %d 段 30 秒素材" % 3)


if __name__ == "__main__":
    main()
