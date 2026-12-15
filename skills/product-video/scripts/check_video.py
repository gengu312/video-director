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


def detect_blank_frames(video_path, max_blank):
    if not shutil.which("ffmpeg"):
        raise ValueError("黑屏检查需要 ffmpeg")
    proc = subprocess.run([
        "ffmpeg", "-nostdin", "-v", "info", "-i", str(video_path),
        "-vf", f"blackdetect=d={max_blank:.3f}:pix_th=0.08",
        "-map", "0:v:0", "-f", "null", "-"
    ], capture_output=True, text=True, timeout=180, check=True)
    spans = []
    for line in proc.stderr.splitlines():
        m = re.search(
            r"black_start:([0-9.]+)\s+black_end:([0-9.]+)\s+black_duration:([0-9.]+)",
            line,
        )
        if m:
            spans.append((round(float(m.group(1)), 2), round(float(m.group(2)), 2), round(float(m.group(3)), 2)))
    return spans


def check_mp4_faststart(video_path):
    """Pure-Python MP4 box scan checking whether moov precedes mdat for fast streaming startup.

    Inspired by zinan92/park-studio (MIT). Walks top-level ISO-BMFF boxes rather than raw substring
    search to avoid false positives inside metadata payloads.
    """
    path = Path(video_path)
    if path.suffix.lower() not in {".mp4", ".m4v", ".mov"}:
        return []
    pos = 0
    size = path.stat().st_size
    moov_pos = None
    mdat_pos = None
    with path.open("rb") as fh:
        while pos + 8 <= size:
            fh.seek(pos)
            header = fh.read(8)
            if len(header) < 8:
                break
            box_size = int.from_bytes(header[:4], "big")
            box_type = header[4:8]
            if box_size == 1:
                ext = fh.read(8)
                if len(ext) < 8:
                    break
                box_size = int.from_bytes(ext, "big")
            elif box_size == 0:
                box_size = size - pos
            if box_size < 8:
                break
            if box_type == b"moov" and moov_pos is None:
                moov_pos = pos
            elif box_type == b"mdat" and mdat_pos is None:
                mdat_pos = pos
            if moov_pos is not None and mdat_pos is not None:
                break
            pos += box_size
    if moov_pos is None:
        return ["未找到 moov 头（文件可能损坏或非标准 MP4）"]
    if mdat_pos is not None and moov_pos > mdat_pos:
        return ["未开启 faststart（moov 在 mdat 之后，建议 ffmpeg -c copy -movflags +faststart）"]
    return []


def check_audio_health(video_path, video_seconds, streams, min_mean_db=-50.0,
                       min_peak_db=-30.0, max_peak_db=None, max_drift=0.6):
    if not shutil.which("ffmpeg"):
        raise ValueError("音轨响度检查需要 ffmpeg")
    audio_stream = next((s for s in streams if s.get("codec_type") == "audio"), None)
    if not audio_stream:
        return ["缺少音轨"]
    issues = []
    video_stream = next(
        (s for s in streams if s.get("codec_type") == "video"
         and not s.get("disposition", {}).get("attached_pic")),
        None,
    )
    ref_seconds = video_seconds
    if video_stream and video_stream.get("duration") is not None:
        try:
            ref_seconds = float(video_stream["duration"])
        except ValueError:
            pass
    raw_dur = audio_stream.get("duration")
    if raw_dur is not None:
        try:
            audio_seconds = float(raw_dur)
            drift = abs(audio_seconds - ref_seconds)
            if drift > max_drift:
                issues.append(f"音画时长偏差(音轨{audio_seconds:.2f}s vs 视轨{ref_seconds:.2f}s)")
        except ValueError:
            pass
    proc = subprocess.run([
        "ffmpeg", "-nostdin", "-v", "info", "-i", str(video_path),
        "-map", "0:a:0", "-af", "volumedetect", "-f", "null", "-"
    ], capture_output=True, text=True, timeout=180, check=True)
    mean_m = re.search(r"mean_volume:\s*(-?[0-9.]+)\s*dB", proc.stderr)
    max_m = re.search(r"max_volume:\s*(-?[0-9.]+)\s*dB", proc.stderr)
    if mean_m:
        mean_db = float(mean_m.group(1))
        if mean_db < min_mean_db:
            issues.append(f"平均响度过低({mean_db:.1f}dB<{min_mean_db:g}dB，疑似空音轨)")
    if max_m:
        peak_db = float(max_m.group(1))
        if peak_db < min_peak_db:
            issues.append(f"峰值响度过低({peak_db:.1f}dB<{min_peak_db:g}dB)")
        if max_peak_db is not None and peak_db > max_peak_db:
            issues.append(f"峰值响度疑似削波({peak_db:.1f}dB>{max_peak_db:g}dB)")
    return issues


def main():
    parser = argparse.ArgumentParser(description="检查视频交付规格与常见画面/字幕质量门禁")
    parser.add_argument("file")
    parser.add_argument("--size")
    parser.add_argument("--fps", type=Fraction)
    parser.add_argument("--max-seconds", type=float)
    parser.add_argument("--audio", action="store_true")
    parser.add_argument("--check-audio-level", action="store_true", help="检查音轨实际响度（防空音轨）与音画时长偏差")
    parser.add_argument("--min-audio-db", type=float, default=-50.0, help="音轨最低可听平均响度 dB（默认 -50）")
    parser.add_argument("--max-peak-db", type=float, help="音轨最高允许峰值响度 dB（如 -0.5，防削波爆音）")
    parser.add_argument("--max-audio-drift", type=float, default=0.6, help="允许的最大音画时长偏差秒数（默认 0.6）")
    parser.add_argument("--check-faststart", action="store_true", help="检查 MP4/MOV 是否已将 moov 置于 mdat 之前（网页/平台秒开）")
    parser.add_argument("--max-freeze", type=float, help="允许的最长连续静止秒数，超时报死帧")
    parser.add_argument("--max-blank", type=float, help="允许的最长连续纯黑/空白秒数，超时报黑屏")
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
    if args.max_blank is not None and (not math.isfinite(args.max_blank) or args.max_blank <= 0):
        parser.error("--max-blank 必须是正数")
    if not math.isfinite(args.max_audio_drift) or args.max_audio_drift < 0:
        parser.error("--max-audio-drift 不能为负数")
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
    if args.check_audio_level:
        audio_issues = check_audio_health(
            args.file, seconds, streams,
            min_mean_db=args.min_audio_db,
            max_peak_db=args.max_peak_db,
            max_drift=args.max_audio_drift,
        )
        if audio_issues:
            errors["audio_level"] = "音轨异常: " + "；".join(audio_issues)
    if args.check_faststart:
        fs_issues = check_mp4_faststart(args.file)
        if fs_issues:
            errors["faststart"] = "；".join(fs_issues)
    if args.max_freeze is not None:
        freezes = detect_freezes(args.file, args.max_freeze, seconds)
        if freezes:
            detail = "、".join(f"{a}s–{b}s({d}s)" for a, b, d in freezes[:5])
            errors["freeze"] = f"静止死帧过长: {detail}"
    if args.max_blank is not None:
        blanks = detect_blank_frames(args.file, args.max_blank)
        if blanks:
            detail = "、".join(f"{a}s–{b}s({d}s)" for a, b, d in blanks[:5])
            errors["blank"] = f"纯黑/空白画面过长: {detail}"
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
