"""Validate a frame timeline, compile word-anchored drafts, and export marker tracks."""
import argparse
import json
import math
import re
import unicodedata
import wave
from pathlib import Path


def validate_timeline(data):
    if not isinstance(data, dict):
        raise ValueError("时间轴必须是对象")
    for key in ("fps", "durationFrames"):
        if type(data.get(key)) is not int or data[key] < 1:
            raise ValueError(f"{key} 应为正整数")
    if not isinstance(data.get("shots"), list) or not data["shots"]:
        raise ValueError("至少需要一个镜头")
    names = set()
    cursor = 0
    for shot in data["shots"]:
        if not isinstance(shot, dict) or not isinstance(shot.get("id"), str):
            raise ValueError("镜头缺少 id")
        name = shot["id"]
        if not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}", name) or name in names:
            raise ValueError(f"重复或无效的镜头 id {name}")
        names.add(name)
        if any(type(shot.get(key)) is not int for key in ("start", "end")) or (
                shot["start"] != cursor or shot["end"] <= cursor):
            raise ValueError(f"镜头 {name} 需要从第 {cursor} 帧开始且长度为正")
        cursor = shot["end"]
        props = shot.setdefault("props", {})
        if not isinstance(props, dict) or "cues" in props:
            raise ValueError("props 必须为对象，cues 由时间轴提供")
    if cursor != data["durationFrames"]:
        raise ValueError("镜头总长和 durationFrames 不符")
    if not isinstance(data.setdefault("events", []), list):
        raise ValueError("events 必须是数组")
    last = -1
    caption_end = 0
    for event in data["events"]:
        if not isinstance(event, dict) or type(event.get("frame")) is not int:
            raise ValueError("事件需要整数帧号")
        frame = event["frame"]
        if not 0 <= frame < cursor or frame < last:
            raise ValueError("事件越界或未按时间排序")
        last = frame
        if event.get("type") not in ("beat", "sfx", "voice", "caption", "motion"):
            raise ValueError("未知事件类型")
        if event["type"] == "caption":
            if (type(event.get("end")) is not int or not frame < event["end"] <= cursor
                    or frame < caption_end or not isinstance(event.get("text"), str)
                    or not event["text"].strip()):
                raise ValueError("字幕重叠、越界或为空")
            caption_end = event["end"]
    json.dumps(data, allow_nan=False)
    return data


def load_timeline(path):
    return validate_timeline(json.loads(Path(path).read_text(encoding="utf-8")))


def _norm_char(ch):
    ch = unicodedata.normalize("NFKC", ch).casefold()
    if ch.isspace() or unicodedata.category(ch).startswith(("P", "S")):
        return ""
    return ch


def _parse_srt_time(raw):
    match = re.fullmatch(r"(\d+):(\d{2}):(\d{2})[,.](\d{3})", raw.strip())
    if not match:
        raise ValueError(f"无法解析 SRT 时间: {raw}")
    h, m, s, ms = (int(part) for part in match.groups())
    return h * 3600 + m * 60 + s + ms / 1000.0


def load_word_timings(path):
    """Load word or subtitle timings from JSON or SRT."""
    path = Path(path).resolve(strict=True)
    if not path.is_file():
        raise ValueError("词时间表必须是已有文件")
    suffix = path.suffix.lower()
    words = []
    captions = []
    duration = None

    if suffix == ".srt":
        blocks = re.split(r"\r?\n\s*\r?\n", path.read_text(encoding="utf-8-sig").strip())
        for block in blocks:
            lines = [line.strip() for line in block.splitlines() if line.strip()]
            if len(lines) < 2:
                continue
            time_idx = 1 if "-->" in lines[1] else (0 if "-->" in lines[0] else -1)
            if time_idx < 0:
                continue
            left, right = lines[time_idx].split("-->", 1)
            start = _parse_srt_time(left)
            end = _parse_srt_time(right.split()[0])
            text = " ".join(lines[time_idx + 1:]).strip()
            if text and end > start:
                words.append({"text": text, "start": start, "end": end})
                captions.append({"text": text, "start": start, "end": end})
        if words:
            duration = max(item["end"] for item in words)
        return words, captions, duration

    if suffix != ".json":
        raise ValueError("词时间表仅支持 .json 或 .srt")

    payload = json.loads(path.read_text(encoding="utf-8"))
    raw_words = []
    if isinstance(payload, list):
        raw_words = payload
    elif isinstance(payload, dict):
        if isinstance(payload.get("duration"), (int, float)):
            duration = float(payload["duration"])
        if isinstance(payload.get("words"), list):
            raw_words = payload["words"]
        if isinstance(payload.get("segments"), list):
            for seg in payload["segments"]:
                if isinstance(seg, dict):
                    if isinstance(seg.get("words"), list):
                        raw_words.extend(seg["words"])
                    elif seg.get("text") and seg.get("start") is not None and seg.get("end") is not None:
                        captions.append({
                            "text": str(seg["text"]).strip(),
                            "start": float(seg["start"]),
                            "end": float(seg["end"]),
                        })
            if not raw_words and captions:
                raw_words = list(captions)
    else:
        raise ValueError("词时间表 JSON 必须是数组或对象")

    for item in raw_words:
        if not isinstance(item, dict):
            continue
        text = str(item.get("text", item.get("word", ""))).strip()
        if not text:
            continue
        if "start_ms" in item and "end_ms" in item:
            start, end = float(item["start_ms"]) / 1000.0, float(item["end_ms"]) / 1000.0
        else:
            start = item.get("start", item.get("start_sec"))
            end = item.get("end", item.get("end_sec", start))
            if start is None:
                continue
            start, end = float(start), float(end)
        if not (math.isfinite(start) and math.isfinite(end)) or start < 0 or end < start:
            raise ValueError(f"无效词时间项: {item}")
        words.append({"text": text, "start": start, "end": max(end, start)})

    if not words:
        raise ValueError("词时间表中没有有效条目")
    if duration is None:
        duration = max(item["end"] for item in words)
    return words, captions, duration


def _build_char_index(words):
    chars = []
    starts = []
    ends = []
    for item in words:
        norm = [_norm_char(c) for c in item["text"]]
        norm = [c for c in norm if c]
        if not norm:
            continue
        span = max(0.0, item["end"] - item["start"])
        count = len(norm)
        for idx, ch in enumerate(norm):
            chars.append(ch)
            starts.append(item["start"] + span * (idx / count))
            ends.append(item["start"] + span * ((idx + 1) / count))
    return "".join(chars), starts, ends


def _find_anchor(stream, starts, ends, phrase, occurrence=1, use_end=False):
    needle = "".join(_norm_char(c) for c in phrase)
    if not needle:
        raise ValueError(f"无效词锚点: {phrase!r}")
    if type(occurrence) is not int or occurrence < 1:
        raise ValueError(f"occurrence 必须为正整数: {occurrence}")
    pos = -1
    search_from = 0
    for _ in range(occurrence):
        pos = stream.find(needle, search_from)
        if pos < 0:
            raise ValueError(f"词时间表中未找到第 {occurrence} 次出现的 {phrase!r}")
        search_from = pos + 1
    return ends[pos + len(needle) - 1] if use_end else starts[pos]


def compile_anchored_timeline(draft, words, captions=None, audio_duration=None, auto_captions=False):
    """Compile a draft with atWord anchors into a validated frame-exact timeline."""
    if not isinstance(draft, dict):
        raise ValueError("分镜草稿必须是对象")
    fps = draft.get("fps")
    if type(fps) is not int or fps < 1:
        raise ValueError("fps 应为正整数")
    raw_shots = draft.get("shots")
    if not isinstance(raw_shots, list) or not raw_shots:
        raise ValueError("至少需要一个镜头")

    stream, starts, ends = _build_char_index(words)
    pad_tail = float(draft.get("padTailSec", 0.0))
    if not math.isfinite(pad_tail) or pad_tail < 0:
        raise ValueError("padTailSec 不能为负数")

    shot_starts = []
    for idx, shot in enumerate(raw_shots):
        if not isinstance(shot, dict) or not isinstance(shot.get("id"), str):
            raise ValueError("镜头缺少 id")
        if "atWord" in shot:
            sec = _find_anchor(
                stream, starts, ends, shot["atWord"],
                shot.get("occurrence", 1), bool(shot.get("atEnd", False))
            ) + float(shot.get("offsetSec", 0.0))
            frame = max(0, int(round(sec * fps)))
        elif "start" in shot:
            if type(shot["start"]) is not int or shot["start"] < 0:
                raise ValueError(f"镜头 {shot['id']} 的 start 应为非负整数")
            frame = shot["start"]
        elif idx == 0:
            frame = 0
        else:
            raise ValueError(f"镜头 {shot['id']} 需要提供 atWord 或 start")
        if idx == 0 and frame != 0:
            raise ValueError("首镜头必须从第 0 帧开始")
        shot_starts.append(frame)

    if type(draft.get("durationFrames")) is int and draft["durationFrames"] >= 1:
        duration_frames = draft["durationFrames"]
    else:
        base_sec = audio_duration if audio_duration is not None else (ends[-1] if ends else 0.0)
        duration_frames = max(1, int(math.ceil((base_sec + pad_tail) * fps)))
    if shot_starts[-1] >= duration_frames:
        raise ValueError("最后一个镜头起点超出总时长，请调大 durationFrames 或 padTailSec")

    shots = []
    for idx, shot in enumerate(raw_shots):
        start = shot_starts[idx]
        end = shot_starts[idx + 1] if idx + 1 < len(raw_shots) else duration_frames
        if end <= start:
            raise ValueError(f"镜头 {shot['id']} 起点({start})与下一镜头({end})冲突或顺序倒置")
        compiled_shot = {"id": shot["id"], "start": start, "end": end}
        if shot.get("props"):
            compiled_shot["props"] = shot["props"]
        shots.append(compiled_shot)

    events = []
    for event in draft.get("events", []):
        if not isinstance(event, dict):
            raise ValueError("事件必须是对象")
        item = {k: v for k, v in event.items()
                if k not in ("atWord", "endWord", "occurrence", "endOccurrence", "offsetSec", "atEnd")}
        if "atWord" in event:
            sec = _find_anchor(
                stream, starts, ends, event["atWord"],
                event.get("occurrence", 1), bool(event.get("atEnd", False))
            ) + float(event.get("offsetSec", 0.0))
            item["frame"] = max(0, min(duration_frames - 1, int(round(sec * fps))))
        if item.get("type") == "caption" and "endWord" in event:
            end_sec = _find_anchor(
                stream, starts, ends, event["endWord"],
                event.get("endOccurrence", event.get("occurrence", 1)), True
            ) + float(event.get("offsetSec", 0.0))
            item["end"] = max(item["frame"] + 1, min(duration_frames, int(round(end_sec * fps))))
        events.append(item)

    if auto_captions and captions:
        has_captions = any(ev.get("type") == "caption" for ev in events)
        if not has_captions:
            cursor = 0
            for cap in captions:
                f0 = max(cursor, int(round(cap["start"] * fps)))
                f1 = min(duration_frames, max(f0 + 1, int(round(cap["end"] * fps))))
                if f0 >= duration_frames:
                    break
                events.append({"frame": f0, "type": "caption", "end": f1, "text": cap["text"]})
                cursor = f1

    events.sort(key=lambda ev: (ev["frame"], 0 if ev.get("type") != "caption" else 1))
    result = {"fps": fps, "durationFrames": duration_frames, "shots": shots, "events": events}
    return validate_timeline(result)


VAGUE_BUZZWORDS = (
    "炫酷", "高级感", "质感拉满", "震撼", "大气", "赛博朋克", "丝滑流畅",
    "sleek", "stunning", "cinematic", "breathtaking", "dynamic", "modern", "futuristic",
)
TEXT_ONLY_HINTS = {"text", "title", "slide", "card", "bullet", "quote", "typography", "ppt"}


def lint_plan(data, max_shot_sec=8.0):
    """Advisory pre-render check for slideshow/monotony risks on a validated timeline."""
    fps = data["fps"]
    shots = data["shots"]
    events = data.get("events", [])
    warnings = []

    # 1. Long static-risk shots with no internal motion/beat events
    for shot in shots:
        dur = (shot["end"] - shot["start"]) / fps
        if dur > max_shot_sec:
            inner = [
                ev for ev in events
                if ev.get("type") in ("motion", "beat")
                and shot["start"] < ev["frame"] < shot["end"]
            ]
            if not inner:
                warnings.append(
                    f"镜头 {shot['id']} 长达 {dur:.1f}s 且无内部 motion/beat 事件，易显拖沓或死帧"
                )

    # 2. Repetitive consecutive layouts/templates/transitions (when declared in props)
    for field, label in (("layout", "布局"), ("template", "模板"), ("shotType", "景别"), ("transition", "转场")):
        run_val = None
        run_ids = []
        for shot in shots:
            val = shot.get("props", {}).get(field)
            if isinstance(val, str) and val.strip():
                norm = val.strip().casefold()
                if norm == run_val:
                    run_ids.append(shot["id"])
                else:
                    if len(run_ids) >= 3:
                        warnings.append(f"连续 {len(run_ids)} 镜使用相同{label}({run_val}): {', '.join(run_ids)}")
                    run_val = norm
                    run_ids = [shot["id"]]
            else:
                if len(run_ids) >= 3:
                    warnings.append(f"连续 {len(run_ids)} 镜使用相同{label}({run_val}): {', '.join(run_ids)}")
                run_val = None
                run_ids = []
        if len(run_ids) >= 3:
            warnings.append(f"连续 {len(run_ids)} 镜使用相同{label}({run_val}): {', '.join(run_ids)}")

    # 3. Text-card / slideshow overreliance (only when shots >= 3 and layout/kind hints exist)
    if len(shots) >= 3:
        text_shots = []
        for shot in shots:
            props = shot.get("props", {})
            kind = str(props.get("layout") or props.get("kind") or props.get("template") or "").strip().casefold()
            has_media = any(props.get(k) for k in ("media", "src", "video", "image", "clip", "scene", "component"))
            if kind in TEXT_ONLY_HINTS and not has_media:
                text_shots.append(shot["id"])
        ratio = len(text_shots) / len(shots)
        if ratio >= 0.6:
            warnings.append(
                f"纯文字卡片占比过高({len(text_shots)}/{len(shots)} 镜)，存在 PPT 化风险，建议混入实拍/录屏/图示动作"
            )

    # 4. Hollow buzzwords in props without concrete visual subject/action
    for shot in shots:
        props = shot.get("props", {})
        if not props:
            continue
        blob = " ".join(str(v) for v in props.values() if isinstance(v, str))
        hits = [w for w in VAGUE_BUZZWORDS if w in blob.casefold()]
        has_concrete = any(props.get(k) for k in ("subject", "action", "media", "src", "clip", "target"))
        if hits and not has_concrete:
            warnings.append(f"镜头 {shot['id']} 含空洞修饰词({', '.join(hits[:3])})，建议写明具体主体与画面动作")

    return warnings


def timestamp(frame, fps):
    seconds, milliseconds = divmod(round(frame * 1000 / fps), 1000)
    hours, remainder = divmod(seconds, 3600)
    minutes, seconds = divmod(remainder, 60)
    return f"{hours:02}:{minutes:02}:{seconds:02},{milliseconds:03}"


def click_track(data, path):
    rate = 48000
    length = round(rate * data["durationFrames"] / data["fps"])
    markers = sorted({round(event["frame"] * rate / data["fps"]) for event in data["events"]
                      if event["type"] in ("beat", "sfx")})
    sound = b"".join(int(4500 * math.sin(index * math.tau * 880 / rate)
                         * math.exp(-index / 430)).to_bytes(2, "little", signed=True)
                     for index in range(2400))
    with wave.open(str(path), "wb") as output:
        output.setparams((1, 2, rate, length, "NONE", ""))
        cursor = 0
        for marker, following in zip(markers, markers[1:] + [length]):
            while cursor < marker:
                size = min(rate, marker - cursor)
                output.writeframesraw(bytes(2 * size))
                cursor += size
            chunk = sound[:2 * (following - marker)]
            output.writeframesraw(chunk)
            cursor += len(chunk) // 2
        while cursor < length:
            size = min(rate, length - cursor)
            output.writeframesraw(bytes(2 * size))
            cursor += size


def main():
    parser = argparse.ArgumentParser(description="检查分镜、按词锚点编译时间轴，并导出字幕和试听节拍")
    parser.add_argument("timeline", type=Path)
    parser.add_argument("--words", type=Path, help="词级时间戳 JSON 或 SRT，用于将 atWord 草稿编译为精确帧时间轴")
    parser.add_argument("--out", type=Path, help="输出编译后的 timeline.json 路径（配合 --words）")
    parser.add_argument("--auto-captions", action="store_true", help="从 --words 的 SRT/segments 自动填充字幕事件")
    parser.add_argument("--overwrite", action="store_true", help="允许覆盖 --out 已有文件")
    parser.add_argument("--srt", type=Path)
    parser.add_argument("--clicks", type=Path)
    parser.add_argument("--lint-plan", action="store_true", help="渲染前检查分镜单调、过长无动效与 PPT 化风险（默认仅告警不阻断）")
    parser.add_argument("--max-shot-sec", type=float, default=8.0, help="--lint-plan 单镜无内部事件告警阈值秒数（默认 8.0）")
    parser.add_argument("--strict-lint", action="store_true", help="配合 --lint-plan 使用：发现告警时返回非零退出码")
    args = parser.parse_args()

    if args.strict_lint and not args.lint_plan:
        parser.error("--strict-lint 需要同时指定 --lint-plan")
    if args.max_shot_sec <= 0:
        parser.error("--max-shot-sec 必须为正数")

    if args.out and not args.words:
        parser.error("--out 需要同时提供 --words")
    if args.words:
        draft = json.loads(args.timeline.read_text(encoding="utf-8"))
        words, caps, duration = load_word_timings(args.words)
        data = compile_anchored_timeline(draft, words, caps, duration, args.auto_captions)
        if args.out:
            out = args.out.parent.resolve() / args.out.name
            if out.suffix.lower() != ".json" or out.is_symlink():
                parser.error("请指定安全的 .json 输出路径")
            if out.exists() and (not out.is_file() or not args.overwrite):
                parser.error("输出文件已存在，请更换路径或加 --overwrite")
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    else:
        data = load_timeline(args.timeline)

    for output, extension in ((args.srt, ".srt"), (args.clicks, ".wav")):
        if output and (output.exists() or output.is_symlink() or output.suffix.lower() != extension):
            parser.error(f"请指定未使用的 {extension} 输出路径")
    fps = data["fps"]
    captions = [event for event in data["events"] if event["type"] == "caption"]
    if args.srt:
        args.srt.write_text("".join(
            f"{index}\n{timestamp(item['frame'], fps)} --> {timestamp(item['end'], fps)}\n"
            f"{item['text']}\n\n" for index, item in enumerate(captions, 1)), encoding="utf-8")
    if args.clicks:
        click_track(data, args.clicks)
    print(f"{len(data['shots'])} 镜头，{len(captions)} 条字幕，{data['durationFrames']/fps:.3f} 秒")
    if args.lint_plan:
        warnings = lint_plan(data, max_shot_sec=args.max_shot_sec)
        if warnings:
            for item in warnings:
                print(f"[预检提示] {item}")
            if args.strict_lint:
                raise SystemExit(f"分镜预检发现 {len(warnings)} 项风险")
        else:
            print("[预检通过] 未发现明显单调或 PPT 化风险")


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, json.JSONDecodeError) as error:
        raise SystemExit(str(error)) from error
