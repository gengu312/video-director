import argparse
import json
import math
import re
import shutil
import sqlite3
import subprocess
import sys
from fractions import Fraction
from pathlib import Path

from review import KINDS, record_check
from timeline import load_timeline, load_word_timings


def detect_freezes(video_path, max_freeze, video_seconds):
    if not shutil.which("ffmpeg"):
        raise ValueError("静止帧检查需要 ffmpeg")
    proc = subprocess.run([
        "ffmpeg", "-nostdin", "-v", "info", "-i", str(video_path),
        "-vf", f"freezedetect=n=-45dB:d={max_freeze:.3f}",
        "-map", "0:v:0", "-f", "null", "-"
    ], capture_output=True, text=True, timeout=180, check=True)
    spans = []
    start = None
    for line in proc.stderr.splitlines():
        m_start = re.search(r"freeze_start:\s*([0-9.]+)", line)
        if m_start:
            start = float(m_start.group(1))
            continue
        m_end = re.search(r"freeze_end:\s*([0-9.]+)", line)
        m_dur = re.search(r"freeze_duration:\s*([0-9.]+)", line)
        if m_end and start is not None:
            end = float(m_end.group(1))
            dur = float(m_dur.group(1)) if m_dur else max(0.0, end - start)
            spans.append((round(start, 2), round(end, 2), round(dur, 2)))
            start = None
    if start is not None and video_seconds - start >= max_freeze - 1e-6:
        spans.append((round(start, 2), round(video_seconds, 2), round(video_seconds - start, 2)))
    return spans


def detect_flicker(video_path, threshold=30.0):
    if not shutil.which("ffmpeg"):
        raise ValueError("闪烁检查需要 ffmpeg")
    proc = subprocess.run([
        "ffmpeg", "-nostdin", "-v", "error", "-i", str(video_path),
        "-vf", "scale=160:-2,signalstats,metadata=mode=print:file=-",
        "-map", "0:v:0", "-f", "null", "-"
    ], capture_output=True, text=True, timeout=180, check=True)
    samples = []
    pts = None
    for line in proc.stdout.splitlines():
        m_pts = re.search(r"pts_time:([0-9.]+)", line)
        if m_pts:
            pts = float(m_pts.group(1))
            continue
        m_y = re.search(r"lavfi\.signalstats\.YAVG=([0-9.]+)", line)
        if m_y and pts is not None:
            samples.append((pts, float(m_y.group(1))))
            pts = None
    events = []
    for i in range(1, len(samples) - 1):
        t0, y0 = samples[i - 1]
        t1, y1 = samples[i]
        d1 = y1 - y0
        if abs(d1) < threshold:
            continue
        for j in (i + 1, min(i + 2, len(samples) - 1)):
            t2, y2 = samples[j]
            if t2 - t0 > 0.18:
                break
            d2 = y2 - y1
            if d1 * d2 < 0 and abs(d2) >= threshold:
                sec = round(t1, 2)
                if not events or sec - events[-1] >= 0.25:
                    events.append(sec)
                break
    return events


def check_captions(video_seconds, timeline_path=None, srt_path=None,
                   max_chars=28, max_cps=12.0):
    items = []
    if timeline_path:
        data = load_timeline(timeline_path)
        fps = data["fps"]
        for ev in data.get("events", []):
            if ev.get("type") == "caption":
                items.append({
                    "start": ev["frame"] / fps,
                    "end": ev["end"] / fps,
                    "text": ev["text"],
                })
    if srt_path:
        _, caps, _ = load_word_timings(srt_path)
        items.extend(caps)

    problems = []
    for idx, cap in enumerate(items, 1):
        compact = re.sub(r"\s+", "", cap["text"])
        chars = len(compact)
        dur = max(0.001, cap["end"] - cap["start"])
        cps = chars / dur
        if cap["end"] > video_seconds + 0.15:
            problems.append(f"字幕#{idx} 越出片尾({cap['end']:.2f}s>{video_seconds:.2f}s)")
        if chars > max_chars:
            problems.append(f"字幕#{idx} 过长({chars}字>{max_chars}字)")
        if cps > max_cps:
            problems.append(f"字幕#{idx} 语速过密({cps:.1f}字/秒>{max_cps:g})")
    return problems


def main():
    parser = argparse.ArgumentParser(description="检查视频交付规格与常见画面/字幕质量门禁")
    parser.add_argument("file")
    parser.add_argument("--size")
    parser.add_argument("--fps", type=Fraction)
    parser.add_argument("--max-seconds", type=float)
    parser.add_argument("--audio", action="store_true")
    parser.add_argument("--max-freeze", type=float, help="允许的最长连续静止秒数，超时报死帧")
    parser.add_argument("--check-flicker", action="store_true", help="检查相邻帧剧烈明暗反转闪烁")
    parser.add_argument("--timeline", type=Path, help="检查 timeline.json 字幕密度与越界")
    parser.add_argument("--srt", type=Path, help="检查外挂 SRT 字幕密度与越界")
    parser.add_argument("--max-caption-chars", type=int, default=28, help="单条字幕最大字数（默认 28）")
    parser.add_argument("--max-chars-per-sec", type=float, default=12.0, help="字幕最大阅读密度字/秒（默认 12）")
    parser.add_argument("--review", choices=KINDS)
    parser.add_argument("--project")
    args = parser.parse_args()
    if args.review and not args.project:
        parser.error("--review 需要 --project 指定项目根目录")
    if args.max_seconds is not None and (not math.isfinite(args.max_seconds) or args.max_seconds <= 0):
        parser.error("限时必须是正数")
    if args.max_freeze is not None and (not math.isfinite(args.max_freeze) or args.max_freeze <= 0):
        parser.error("--max-freeze 必须是正数")
    if args.max_caption_chars < 1 or not math.isfinite(args.max_chars_per_sec) or args.max_chars_per_sec <= 0:
        parser.error("字幕阈值必须为正数")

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
    if args.max_freeze is not None:
        freezes = detect_freezes(args.file, args.max_freeze, seconds)
        if freezes:
            detail = "、".join(f"{a}s–{b}s({d}s)" for a, b, d in freezes[:5])
            errors["freeze"] = f"静止死帧过长: {detail}"
    if args.check_flicker:
        flickers = detect_flicker(args.file)
        if flickers:
            detail = "、".join(f"{t}s" for t in flickers[:5])
            errors["flicker"] = f"检测到异常闪烁: {detail}"
    if args.timeline or args.srt:
        cap_issues = check_captions(
            seconds, args.timeline, args.srt, args.max_caption_chars, args.max_chars_per_sec
        )
        if cap_issues:
            errors["captions"] = "字幕问题: " + "；".join(cap_issues[:5])

    if args.review:
        try:
            record_check(args, errors)
        except (OSError, ValueError, sqlite3.Error) as error:
            print(f"复盘未写入：{error}", file=sys.stderr)
    if errors:
        raise SystemExit("，".join(errors.values()))


if __name__ == "__main__":
    main()
