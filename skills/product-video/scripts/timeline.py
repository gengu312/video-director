"""Validate a frame timeline and export optional marker tracks."""
import argparse
import json
import math
import re
import wave
from pathlib import Path


def load_timeline(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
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
    parser = argparse.ArgumentParser(description="检查分镜并按帧导出字幕和试听节拍")
    parser.add_argument("timeline", type=Path)
    parser.add_argument("--srt", type=Path)
    parser.add_argument("--clicks", type=Path)
    args = parser.parse_args()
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


if __name__ == "__main__":
    main()
