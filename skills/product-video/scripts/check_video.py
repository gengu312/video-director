import argparse
import json
import subprocess
import math
import sqlite3
import sys
from fractions import Fraction
from review import KINDS, record_check


def main():
    parser = argparse.ArgumentParser(description="检查视频交付规格")
    parser.add_argument("file")
    parser.add_argument("--size")
    parser.add_argument("--fps", type=Fraction)
    parser.add_argument("--max-seconds", type=float)
    parser.add_argument("--audio", action="store_true")
    parser.add_argument("--review", choices=KINDS)
    parser.add_argument("--project")
    args = parser.parse_args()
    if args.review and not args.project:
        parser.error("--review 需要 --project 指定项目根目录")
    if args.max_seconds is not None and (not math.isfinite(args.max_seconds) or args.max_seconds <= 0):
        parser.error("限时必须是正数")
    probe = subprocess.check_output([
        "ffprobe", "-v", "error", "-show_streams", "-show_format",
        "-of", "json", args.file,
    ], timeout=60)
    data = json.loads(probe)
    streams = data["streams"]
    video = next((stream for stream in streams if stream["codec_type"] == "video"
                  and not stream.get("disposition", {}).get("attached_pic")), None)
    if not video:
        raise SystemExit("未找到视频轨")
    size = f'{video["width"]}x{video["height"]}'
    fps = Fraction(video["avg_frame_rate"])
    seconds = float(data["format"]["duration"])
    audio = any(stream["codec_type"] == "audio" for stream in streams)
    print(f"{size} · {fps} fps · {seconds:.3f} 秒 · {'有音轨' if audio else '无音轨'}")
    errors = {}
    if args.size and size != args.size:
        errors["size"] = "分辨率不符"
    if args.fps is not None and fps != args.fps:
        errors["fps"] = "平均帧率不符"
    if args.max_seconds is not None and seconds > args.max_seconds:
        errors["duration"] = f"超时 {seconds - args.max_seconds:.3f} 秒"
    if args.audio and not audio:
        errors["audio"] = "缺少音轨"
    if args.review:
        try:
            record_check(args, errors)
        except (OSError, ValueError, sqlite3.Error) as error:
            print(f"复盘未写入：{error}", file=sys.stderr)
    if errors:
        raise SystemExit("，".join(errors.values()))


if __name__ == "__main__":
    main()
