"""Build a private, local reference breakdown and an editable production timeline."""
import argparse
import json
import math
import re
import subprocess
import tempfile
from fractions import Fraction
from pathlib import Path

from timeline import load_timeline


INPUT = ["-protocol_whitelist", "file", "-format_whitelist", "mov,matroska,avi,flv,mpegts,mpeg,ogg"]


def run(command, cwd=None):
    return subprocess.run(command, cwd=cwd, capture_output=True, text=True,
                          check=True, timeout=300, errors="replace")


def probe(video):
    info = json.loads(run(["ffprobe", "-v", "error", *INPUT, "-show_streams",
                           "-show_format", "-of", "json", str(video)]).stdout)
    stream = next((item for item in info["streams"] if item["codec_type"] == "video"
                   and not item.get("disposition", {}).get("attached_pic")), None)
    if not stream:
        raise ValueError("缺少画面")
    duration = float(stream.get("duration", info["format"].get("duration", 0)))
    if not 0 < duration <= 3600:
        raise ValueError("需要时长明确且不超过一小时的片段")
    return {"width": stream["width"], "height": stream["height"], "seconds": duration,
            "averageRate": stream.get("avg_frame_rate", "0/0"),
            "hasAudio": any(item["codec_type"] == "audio" for item in info["streams"])}


def audio_stats(command):
    log = run([*command, "-map", "0:a:0", "-af",
               "silencedetect=n=-40dB:d=0.3,volumedetect", "-f", "null", "-"]).stderr
    levels = {key: float(value) for key, value in re.findall(
        r"(mean_volume|max_volume):\s+(-?[\d.]+) dB", log)}
    starts = re.findall(r"silence_start: ([\d.e+-]+)", log)
    ends = re.findall(r"silence_end: ([\d.e+-]+)", log)
    levels["silenceSeconds"] = [[float(start), float(end)] for start, end in zip(starts, ends)]
    return levels


def measure(command, filters, key):
    graph = f"setpts=PTS-STARTPTS,scale=192:108,format=yuv420p,{filters},metadata=print:key={key}:file=-"
    log = run([*command, "-map", "0:V:0", "-vf", graph, "-f", "null", "-"]).stdout
    pattern = rf"pts_time:\s*([\d.e+-]+)\s+{re.escape(key)}=([\d.e+-]+)"
    return [(float(time), float(score)) for time, score in re.findall(pattern, log)]


def boundaries(command, fps, total, threshold):
    scenes = measure(command, "scdet", "lavfi.scd.score")
    if not scenes:
        raise ValueError("无法读取画面变化数据，请检查 FFmpeg 的 scdet 过滤器")
    gap = max(3, round(0.35 * fps))
    cuts = [0]
    for time, score in scenes:
        frame = round(time * fps)
        if score >= threshold and cuts[-1] + gap <= frame <= total - gap:
            cuts.append(frame)
    cuts.append(total)
    if len(cuts) > 181:
        raise ValueError("超过 180 个镜头，请分段分析或调高 --threshold")
    changes = measure(command, "fps=4,signalstats", "lavfi.signalstats.YDIF")
    peaks = []
    for index in range(1, len(changes) - 1):
        time, score = changes[index]
        if score >= 1 and changes[index - 1][1] < score >= changes[index + 1][1]:
            peaks.append((score, round(time * fps)))
    candidates = []
    for score, frame in sorted(peaks, reverse=True):
        if min(abs(frame - cut) for cut in cuts) < gap:
            continue
        if all(abs(frame - item["frame"]) >= max(3, fps) for item in candidates):
            candidates.append({"frame": frame, "change": round(score, 3)})
        if len(candidates) == 60:
            break
    return cuts, sorted(candidates, key=lambda item: item["frame"])


def tiles(command, folder, fps, frames, columns, rows, target, count=1):
    select = "+".join(f"eq(n,{frame})" for frame in frames)
    graph = (f"setpts=PTS-STARTPTS,fps={fps},tpad=stop_mode=clone:stop={fps},"
             f"select='{select}',scale=400:300:force_original_aspect_ratio=decrease,"
             f"pad=400:300:(ow-iw)/2:(oh-ih)/2,tile={columns}x{rows}")
    run([*command, "-map", "0:V:0", "-vf", graph, "-fps_mode", "passthrough",
         "-frames:v", str(count), "-q:v", "3", target], folder)
    for index in range(1, count + 1):
        path = folder / (target % index if "%" in target else target)
        if not path.is_file() or not path.stat().st_size:
            raise ValueError(f"未生成 {path.name}")


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False) + "\n",
                    encoding="utf-8")


def breakdown(args, folder):
    video = args.video.resolve(strict=True)
    if not video.is_file():
        raise ValueError("输入应为本机视频文件")
    meta = probe(video)
    rate = Fraction(meta["averageRate"])
    fps = args.fps or max(1, min(120, round(rate)))
    total = round(meta["seconds"] * fps)
    if total < 3:
        raise ValueError("片段不足三个目标帧")
    command = ["ffmpeg", "-nostdin", "-n", "-hide_banner", *INPUT, "-i", str(video)]
    cuts, candidates = boundaries(command, fps, total, args.threshold)
    audio = audio_stats(command) if meta["hasAudio"] else None
    shots = []
    picks = []
    lines = ["# 参考片拆解", "", f"目标时间轴 {fps} fps，共 {total} 帧，区间不含结束帧。",
             "切点与变化点均需看图核对。以下帧号属于目标时间轴。", "",
             "![全片总览](storyboard.jpg)", "", "## 镜头证据", "",
             "| 镜头 | 秒 | 目标帧 | 画面、运镜与文字 | 制作推断及依据 |",
             "|---|---|---|---|---|"]
    for number, (start, end) in enumerate(zip(cuts, cuts[1:]), 1):
        name = f"shot_{number:03}"
        shots.append({"id": name, "start": start, "end": end})
        picks.extend([start, (start + end) // 2, end - 1])
        lines.append(f"| [{name}](shots/{name}.jpg) | {start/fps:.3f}–{end/fps:.3f} "
                     f"| {start}–{end} | 待看图 | 待核对 |")
    (folder / "shots").mkdir()
    tiles(command, folder, fps, picks, 3, 1, "shots/shot_%03d.jpg", len(shots))
    overview = sorted({round(index * (total - 1) / 11) for index in range(12)})
    tiles(command, folder, fps, overview, 4, 3, "storyboard.jpg")
    links = []
    if candidates:
        radius = max(1, round(fps / 4))
        moments = []
        (folder / "changes").mkdir()
        for index, item in enumerate(candidates, 1):
            frame = item["frame"]
            item["frames"] = [frame - radius, frame, frame + radius]
            item["image"] = f"changes/change_{index:03}.jpg"
            moments.extend(item["frames"])
            links.append(f"[{frame/fps:.2f} 秒]({item['image']})")
        tiles(command, folder, fps, moments, 3, 1, "changes/change_%03d.jpg", len(candidates))
    lines.extend(["", "## 镜内变化候选", "", "、".join(links) or "未检测到",
                  "", "## 声音", "", f"平均 / 峰值 dBFS 为 {audio.get('mean_volume')} / "
                  f"{audio.get('max_volume')}，静音区间 {len(audio['silenceSeconds'])} 处。"
                  if audio else "无音轨。"])
    dense = []
    if args.focus:
        start, end = args.focus
        if not 0 <= start < end <= meta["seconds"]:
            raise ValueError("局部区间越界")
        first = math.ceil(start * fps)
        stop = min(total, math.ceil(end * fps))
        dense = list(range(first, stop, max(1, round(args.every * fps))))
        if not 1 <= len(dense) <= 60:
            raise ValueError("局部抽帧应在 1–60 张之间，请调整范围或间隔")
        tiles(command, folder, fps, dense, 5, math.ceil(len(dense) / 5), "focus.jpg")
        lines.extend(["", "![局部密集抽帧](focus.jpg)", "", f"按行读取，目标帧 {dense}"])
    lines.extend(["", "## 原创方案（看图后填写）", "", "受众、开场、信息节奏与收尾：",
                  "", "各镜头的自有素材、构图、动作、时长、字幕与声音：",
                  "", "原创画面提示词、动态提示词或代码参数及验收点：", ""])
    save(folder / "shots_manifest.json", {"media": meta, "audio": audio, "fps": fps,
         "shots": shots, "stripFrames": picks, "overviewFrames": overview,
         "focusFrames": dense, "changes": candidates})
    timeline = folder / "timeline.json"
    save(timeline, {"fps": fps, "durationFrames": total, "shots": shots, "events": []})
    load_timeline(timeline)
    (folder / "VIDEO.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"{len(shots)} 个候选镜头，{len(candidates)} 处镜内变化，{fps} fps")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("video", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--fps", type=int)
    parser.add_argument("--threshold", type=float, default=10)
    parser.add_argument("--focus", type=float, nargs=2, metavar=("START", "END"))
    parser.add_argument("--every", type=float, default=0.1)
    args = parser.parse_args()
    if args.fps is not None and not 1 <= args.fps <= 120:
        parser.error("目标帧率需在 1–120 之间")
    if not 0 < args.threshold <= 100 or not 0 < args.every <= 3600:
        parser.error("请检查切镜阈值和采样间隔")
    if args.output.exists() or args.output.is_symlink():
        parser.error("请指定未使用的输出目录")
    try:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=args.output.parent) as temp:
            folder = Path(temp) / "report"
            folder.mkdir(mode=0o700)
            breakdown(args, folder)
            folder.rename(args.output)
    except subprocess.CalledProcessError as error:
        parser.exit(1, f"媒体处理失败：{error.stderr[-500:]}\n")
    except (OSError, ValueError, KeyError, ZeroDivisionError, subprocess.TimeoutExpired) as error:
        parser.exit(1, f"拆解失败：{error}\n")
    print(args.output / "VIDEO.md")


if __name__ == "__main__":
    main()
