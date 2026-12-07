# -*- coding: utf-8 -*-
"""batch.py — CLI：批量视频处理（转码/切片/封面/烧字幕/批量改名）

    python batch.py --input in --out out --profile vertical --slice 15 \\
        --cover --subtitle --rename --workers 2

产物在 out\：改名后的段 mp4 + 封面 jpg，外加 run.log（每段耗时与命令）。
并发默认 2、上限 4；单个视频失败不中断整批，stderr 尾部写进 run.log。
"""
import argparse
import concurrent.futures
import datetime as dt
import pathlib
import sys

from jobs import process_video

ROOT = pathlib.Path(__file__).resolve().parent


def main():
    ap = argparse.ArgumentParser(description="批量视频处理流水线")
    ap.add_argument("--input", default="in", help="素材目录")
    ap.add_argument("--out", default="out", help="产物目录")
    ap.add_argument("--profile", default="vertical",
                    choices=["vertical", "square", "source"],
                    help="vertical=1080x1920 / square=1080x1080 / source=原始尺寸")
    ap.add_argument("--slice", type=float, default=15, help="切片秒数")
    ap.add_argument("--cover", action="store_true", help="每段抽第 1 秒封面")
    ap.add_argument("--subtitle", action="store_true",
                    help="烧同名 .srt 硬字幕（缺 SRT 自动跳过）")
    ap.add_argument("--rename", action="store_true",
                    help="按 日期_序号_原文件名 改名")
    ap.add_argument("--workers", type=int, default=2,
                    help="并发数（上限 4）")
    ap.add_argument("--clean", action="store_true",
                    help="处理前清空输出目录里的旧产物（重跑不累加）")
    args = ap.parse_args()

    workers = max(1, min(args.workers, 4))
    in_dir = (ROOT / args.input).resolve()
    out_dir = (ROOT / args.out).resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    if args.clean:                     # --clean：清掉上一轮产物，重跑不累加
        import shutil
        for old in out_dir.iterdir():
            if old.is_dir():
                shutil.rmtree(old, ignore_errors=True)
            else:
                old.unlink()

    today = dt.date.today().strftime("%Y%m%d")
    videos = sorted(in_dir.glob("*.mp4"))
    if not videos:
        raise SystemExit("没有找到 .mp4，请先跑 make_samples.py")

    log = out_dir / "run.log"
    lines = ["# 批量视频批处理日志 " +
             dt.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
             "# profile=%s slice=%ss workers=%d" %
             (args.profile, args.slice, workers), ""]

    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
        futs = {ex.submit(process_video, v, out_dir, args.profile,
                          args.slice, args.cover, args.subtitle,
                          args.rename, today): v for v in videos}
        for fut in concurrent.futures.as_completed(futs):
            v = futs[fut]
            try:
                result = fut.result()
            except Exception as e:              # 单个视频炸了不中断整批
                result = {"segments": [], "error": "任务异常: %s" % e,
                          "seconds": 0}
            if result["error"]:
                lines.append("[%s] FAIL %s (%ss): %s"
                             % (v.name, result["error"], result["seconds"],
                                v.name))
                print("  FAIL %s: %s" % (v.name, result["error"]))
            else:
                lines.append("[%s] OK %d 段 (%ss)" %
                             (v.name, len(result["segments"]),
                      result["seconds"]))
                for seg in result["segments"]:
                    lines.append("    seg %s" % seg.name)
                for c in result["commands"]:
                    lines.append("    cmd %s" % c)
                print("  OK %s → %d 段 (%ss)"
                      % (v.name, len(result["segments"]), result["seconds"]))

    log.write_text("\n".join(lines), encoding="utf-8")
    ok_cnt = sum(1 for l in lines if " OK " in l)
    fail_cnt = sum(1 for l in lines if " FAIL " in l)
    print("完成：%d 段成功 / %d 个视频失败，run.log → %s"
          % (ok_cnt, fail_cnt, log))


if __name__ == "__main__":
    main()
