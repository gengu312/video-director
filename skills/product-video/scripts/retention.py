"""Align post-publish retention curve data against a frame timeline for drop-off review."""

import argparse
import csv
import json
import math
from pathlib import Path

from timeline import load_timeline


def load_retention(path):
    """Load (second, retention_pct) samples from JSON or CSV."""
    path = Path(path).resolve(strict=True)
    if not path.is_file():
        raise ValueError("留存数据必须是已有文件")
    suffix = path.suffix.lower()
    raw_points = []
    if suffix == ".json":
        payload = json.loads(path.read_text(encoding="utf-8"))
        items = payload.get("points") if isinstance(payload, dict) else payload
        if not isinstance(items, list):
            raise ValueError("JSON 留存数据必须是数组或含 points 数组的对象")
        for item in items:
            if not isinstance(item, dict):
                raise ValueError("留存数据点必须是对象")
            sec = item.get("second", item.get("time", item.get("sec", item.get("t"))))
            pct = item.get("retention", item.get("pct", item.get("value", item.get("rate"))))
            if sec is None or pct is None:
                raise ValueError("每个数据点都需要 second/time 与 retention/pct 字段")
            raw_points.append((float(sec), float(pct)))
    elif suffix == ".csv":
        with path.open("r", encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            if not reader.fieldnames:
                raise ValueError("CSV 缺少表头")
            cols = {name.strip().lower(): name for name in reader.fieldnames}
            sec_col = next((cols[k] for k in ("second", "seconds", "time", "time_sec", "sec", "t") if k in cols), None)
            pct_col = next((cols[k] for k in ("retention", "retention_pct", "pct", "rate", "value") if k in cols), None)
            if not sec_col or not pct_col:
                raise ValueError("CSV 需要包含时间列(second/time)与留存列(retention/pct)")
            for row in reader:
                if not row[sec_col] or not row[pct_col]:
                    continue
                val = str(row[pct_col]).strip().rstrip("%")
                raw_points.append((float(row[sec_col]), float(val)))
    else:
        raise ValueError("留存数据仅支持 .csv 或 .json")

    if len(raw_points) < 2:
        raise ValueError("至少需要 2 个时间点的留存数据")
    # Normalize 0..1 ratio to 0..100 percentage if all values <= 1.0
    max_pct = max(p for _, p in raw_points)
    scale = 100.0 if 0 < max_pct <= 1.0 else 1.0
    points = sorted((round(s, 3), round(p * scale, 2)) for s, p in raw_points)
    for sec, pct in points:
        if not (math.isfinite(sec) and math.isfinite(pct)) or sec < 0 or not 0 <= pct <= 100:
            raise ValueError(f"无效的留存点: ({sec}, {pct})")
    dedup = {}
    for sec, pct in points:
        dedup[sec] = pct
    return sorted(dedup.items())


def interpolate(points, sec):
    if sec <= points[0][0]:
        return points[0][1]
    if sec >= points[-1][0]:
        return points[-1][1]
    for i in range(1, len(points)):
        x0, y0 = points[i - 1]
        x1, y1 = points[i]
        if x0 <= sec <= x1:
            if x1 == x0:
                return y1
            ratio = (sec - x0) / (x1 - x0)
            return round(y0 + (y1 - y0) * ratio, 2)
    return points[-1][1]


def context_at(timeline, start_sec, end_sec):
    fps = timeline["fps"]
    f0 = int(round(start_sec * fps))
    f1 = max(f0 + 1, int(round(end_sec * fps)))
    shots = [s["id"] for s in timeline["shots"] if s["start"] < f1 and s["end"] > f0]
    captions = [ev["text"] for ev in timeline.get("events", [])
                if ev["type"] == "caption" and ev["frame"] < f1 and ev["end"] > f0]
    markers = [ev.get("name") or ev["type"] for ev in timeline.get("events", [])
               if ev["type"] != "caption" and f0 <= ev["frame"] < f1]
    return {"shots": shots, "captions": captions, "markers": markers}


def analyze(timeline, points, top_n=5):
    fps = timeline["fps"]
    duration = timeline["durationFrames"] / fps
    hook_3s = interpolate(points, min(3.0, duration))
    end_pct = interpolate(points, duration)

    shot_rows = []
    for shot in timeline["shots"]:
        t0, t1 = shot["start"] / fps, shot["end"] / fps
        r0, r1 = interpolate(points, t0), interpolate(points, t1)
        drop = round(r0 - r1, 2)
        span = max(0.001, t1 - t0)
        ctx = context_at(timeline, t0, t1)
        shot_rows.append({
            "shotId": shot["id"],
            "startSec": round(t0, 2),
            "endSec": round(t1, 2),
            "startRetention": r0,
            "endRetention": r1,
            "dropPct": drop,
            "dropPerSec": round(drop / span, 2),
            "captions": ctx["captions"],
        })

    cliffs = []
    for i in range(1, len(points)):
        t0, r0 = points[i - 1]
        t1, r1 = points[i]
        if t0 >= duration:
            break
        drop = round(r0 - r1, 2)
        if drop <= 0:
            continue
        span = max(0.001, t1 - t0)
        ctx = context_at(timeline, t0, min(t1, duration))
        cliffs.append({
            "fromSec": t0,
            "toSec": t1,
            "fromRetention": r0,
            "toRetention": r1,
            "dropPct": drop,
            "dropPerSec": round(drop / span, 2),
            "shots": ctx["shots"],
            "captions": ctx["captions"],
            "markers": ctx["markers"],
        })
    cliffs.sort(key=lambda item: (-item["dropPerSec"], -item["dropPct"]))

    return {
        "durationSec": round(duration, 2),
        "hook3sRetention": hook_3s,
        "endRetention": end_pct,
        "shots": shot_rows,
        "topDropoffs": cliffs[:top_n],
    }


def format_markdown(report):
    lines = [
        "# 发布后留存时间线复盘",
        "",
        f"- 成片时长：{report['durationSec']} 秒",
        f"- 前 3 秒留存：{report['hook3sRetention']}%",
        f"- 结尾留存：{report['endRetention']}%",
        "",
        "## 各镜头留存变化",
        "",
        "| 镜头 | 时间区间 | 起始留存 | 结束留存 | 流失 | 每秒流失 | 对应字幕 |",
        "|---|---|---:|---:|---:|---:|---|",
    ]
    for s in report["shots"]:
        caps = " / ".join(s["captions"]) if s["captions"] else "—"
        lines.append(
            f"| {s['shotId']} | {s['startSec']}s–{s['endSec']}s | {s['startRetention']}% | "
            f"{s['endRetention']}% | -{s['dropPct']}% | {s['dropPerSec']}%/s | {caps} |"
        )
    lines += ["", "## 重点跳出区间（按流失速率排序）", ""]
    if not report["topDropoffs"]:
        lines.append("- 未检测到明显流失区间。")
    for idx, c in enumerate(report["topDropoffs"], 1):
        shots = ", ".join(c["shots"]) or "片尾之外"
        caps = " / ".join(c["captions"]) if c["captions"] else "无字幕"
        lines.append(
            f"{idx}. **{c['fromSec']}s–{c['toSec']}s**（{c['fromRetention']}% → {c['toRetention']}%，"
            f"降 {c['dropPct']}%，速率 {c['dropPerSec']}%/s）｜镜头：{shots}｜字幕：{caps}"
        )
    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description="将发布后的留存曲线对齐时间轴，定位流失镜头与字幕")
    parser.add_argument("retention", type=Path, help="留存数据文件 (.csv 或 .json)")
    parser.add_argument("--timeline", type=Path, required=True, help="对应视频的 timeline.json")
    parser.add_argument("--top", type=int, default=5, help="输出前 N 个最大跳出区间")
    parser.add_argument("--markdown", type=Path, help="可选：写入 Markdown 复盘报告路径")
    parser.add_argument("--json", action="store_true", help="以 JSON 格式输出到标准输出")
    args = parser.parse_args()
    if args.top < 1:
        parser.error("--top 必须为正整数")

    timeline = load_timeline(args.timeline)
    points = load_retention(args.retention)
    report = analyze(timeline, points, args.top)
    if args.markdown:
        out = args.markdown.parent.resolve() / args.markdown.name
        if out.is_symlink() or (out.exists() and not out.is_file()):
            raise ValueError("Markdown 输出路径不安全")
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(format_markdown(report), encoding="utf-8")
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        print(format_markdown(report))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, json.JSONDecodeError) as error:
        raise SystemExit(f"Retention analysis failed: {error}") from error
