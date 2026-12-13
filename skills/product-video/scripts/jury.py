"""Prepare a contact sheet or validate a review from an independent viewer."""
import argparse
import json
import math
import subprocess
from pathlib import Path


WEIGHTS = {"visual": 20, "story": 20, "motion": 15, "sync": 15,
           "readability": 15, "brand": 10, "details": 5}


def sheet(video, output):
    if output.suffix.lower() != ".jpg" or output.exists() or output.is_symlink():
        raise ValueError("请指定未使用的 JPG 输出路径")
    duration = float(subprocess.check_output([
        "ffprobe", "-v", "error", "-select_streams", "V:0", "-show_entries",
        "stream=duration", "-of", "csv=p=0", str(video.resolve())
    ], timeout=30).decode().strip())
    if not math.isfinite(duration) or duration <= 0:
        raise ValueError("无法确定视频长度")
    filters = (f"fps=12/{duration:.9f},scale=400:300:force_original_aspect_ratio=decrease,"
               "pad=400:300:(ow-iw)/2:(oh-ih)/2,tile=4x3")
    subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-n", "-i", str(video.resolve()),
                    "-map", "0:V:0", "-vf", filters, "-frames:v", "1", "-q:v", "2",
                    str(output.resolve())], timeout=180, check=True)
    if not output.is_file():
        raise ValueError("没有生成抽帧图")
    print("抽帧参考秒数", [round(duration * (index + 0.5) / 12, 3) for index in range(12)])


def score(report):
    if (not isinstance(report, dict) or not isinstance(report.get("scores"), dict)
            or set(report["scores"]) != set(WEIGHTS) or not isinstance(report.get("blockers"), list)):
        raise ValueError("评审字段不完整")
    total = weight = 0
    for name, maximum in WEIGHTS.items():
        value = report["scores"][name]
        if value is None:
            continue
        if type(value) not in (int, float) or not 0 <= value <= maximum:
            raise ValueError(f"{name} 超出评分范围")
        total += value
        weight += maximum
    if not weight or not isinstance(report.get("evidence"), str) or not report["evidence"].strip():
        raise ValueError("需要实际评审证据")
    missing = [name for name, value in report["scores"].items() if value is None]
    print(f"已评得分 {total}/{weight}，未评项目 {', '.join(missing) or '无'}")
    if report["blockers"]:
        raise SystemExit("存在阻断问题，按原始评审逐项核对")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--sheet", nargs=2, type=Path, metavar=("VIDEO", "JPG"))
    modes.add_argument("--score", type=Path)
    args = parser.parse_args()
    if args.sheet:
        sheet(*args.sheet)
    else:
        score(json.loads(args.score.read_text(encoding="utf-8")))
