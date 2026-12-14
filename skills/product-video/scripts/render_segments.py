"""Render a trusted Remotion project in resumable, frame-exact shots."""

import argparse
import hashlib
import json
import os
from fractions import Fraction
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory

from timeline import load_timeline


def digest(path):
    result = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            result.update(chunk)
    return result.hexdigest()


def fingerprint(project, entry, timeline, audio, output, cache):
    files = {}

    def fail(error):
        raise error

    for directory, folders, names in os.walk(project, onerror=fail):
        root = Path(directory)
        folders[:] = [name for name in folders if name not in
                      {".git", "node_modules", "out", "dist", "build", "__pycache__"}
                      and root / name != cache]
        for name in names:
            path = root / name
            if path in (timeline, audio, output) or not path.is_file():
                continue
            if (path.suffix.lower() in {".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs",
                                        ".css", ".scss", ".json", ".lock", ".yaml"}
                    or path.relative_to(project).parts[0] in {"public", "src"}
                    or name.startswith(".env")):
                files[str(path.relative_to(project))] = digest(path)
    files[str(entry.relative_to(project))] = digest(entry)
    cli_manifest = project / "node_modules/@remotion/cli/package.json"
    if cli_manifest.is_file():
        files["node_modules/@remotion/cli/package.json"] = digest(cli_manifest)
    files["node_modules/.bin/remotion"] = digest(project / "node_modules/.bin/remotion")
    return key(files)


def key(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, allow_nan=False).encode()).hexdigest()


def verify(path, frames, fps, audio=False):
    info = subprocess.check_output([
        "ffprobe", "-v", "error", "-show_streams", "-of", "json", str(path)
    ], timeout=60)
    streams = json.loads(info)["streams"]
    video = [stream for stream in streams if stream["codec_type"] == "video"]
    sounds = [stream for stream in streams if stream["codec_type"] == "audio"]
    if len(video) != 1 or len(sounds) != int(audio):
        raise ValueError(f"Unexpected stream count in {path}")
    stream = video[0]
    if (stream["codec_name"] != "h264" or int(stream.get("nb_frames", 0)) != frames
            or abs(Fraction(stream["avg_frame_rate"]) - fps) > 0.001):
        raise ValueError(f"Expected H.264, {frames} frames at {fps} fps in {path}")
    return stream["width"], stream["height"], stream["pix_fmt"], stream["time_base"]


def select_shots(shots, fps, shot_ids=None, max_seconds=None):
    if shot_ids and max_seconds is not None:
        raise ValueError("Use either --shots or --max-seconds, not both")
    if shot_ids:
        wanted = [item.strip() for item in shot_ids.split(",") if item.strip()]
        if not wanted:
            raise ValueError("--shots requires at least one shot id")
        by_id = {shot["id"]: shot for shot in shots}
        missing = [name for name in wanted if name not in by_id]
        if missing:
            raise ValueError(f"Unknown shot id(s): {', '.join(missing)}")
        selected = [shot for shot in shots if shot["id"] in set(wanted)]
        return selected
    if max_seconds is not None:
        limit = max(1, int(round(max_seconds * fps)))
        selected = [shot for shot in shots if shot["start"] < limit]
        if not selected:
            raise ValueError("No shots within --max-seconds")
        return selected
    return list(shots)


def render(args):
    project = args.project.resolve(strict=True)
    entry = (project / args.entry).resolve(strict=True)
    timeline = args.timeline.resolve(strict=True)
    audio = args.audio.resolve(strict=True) if args.audio else None
    output = args.output.parent.resolve() / args.output.name
    cache = project / ".render-segments"
    cli = project / "node_modules/.bin/remotion"
    if not entry.is_relative_to(project) or not entry.is_file():
        raise ValueError("Entry must be a file inside the project")
    if not cli.is_file() or not os.access(cli, os.X_OK):
        raise ValueError(f"Missing executable {cli}")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]*", args.composition):
        raise ValueError("Invalid composition ID")
    if audio and not audio.is_file():
        raise ValueError("Audio must be a local file")
    if (output.suffix.lower() != ".mp4" or output.is_symlink()
            or output in (entry, timeline, audio) or output.is_relative_to(cache)
            or output.is_relative_to(project / "node_modules") or cache.is_symlink()
            or any(path.is_relative_to(cache) for path in (entry, timeline, audio) if path)):
        raise ValueError("Unsafe output or cache path")
    if output.exists() and (not output.is_file() or not args.overwrite):
        raise ValueError("Output exists. Use --overwrite to replace a regular MP4")
    for tool in ("ffprobe", "ffmpeg"):
        if not shutil.which(tool):
            raise ValueError(f"Missing {tool}")

    data = load_timeline(timeline)
    fps, total = data["fps"], data["durationFrames"]
    selected = select_shots(data["shots"], fps, args.shots, args.max_seconds)
    selected_frames = sum(shot["end"] - shot["start"] for shot in selected)
    contiguous = all(
        selected[i]["start"] == selected[i - 1]["end"] for i in range(1, len(selected))
    )
    if audio and not contiguous:
        raise ValueError("Non-contiguous --shots cannot be muxed with a single soundtrack; omit --audio")
    audio_start = selected[0]["start"] / fps
    scale, crf = ("0.5", "28") if args.mode == "preview" else ("1", "18")
    source = fingerprint(project, entry, timeline, audio, output, cache)
    base = [1, source, str(entry), args.composition, fps, total, scale, crf]
    cache.mkdir(mode=0o700, exist_ok=True)
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=cache) as scratch:
        work = Path(scratch)
        props_file = work / "props.json"
        manifest = []
        expected = None
        for shot in selected:
            start, end = shot["start"], shot["end"]
            cues = [event for event in data.get("events", [])
                    if start <= event["frame"] < end
                    or (event["type"] == "caption" and event["frame"] < start < event["end"])]
            props = {**shot.get("props", {}), "cues": cues}
            token = key([base, shot["id"], start, end, props])
            part = cache / f"{token}.mp4"
            checksum = cache / f"{token}.sha256"
            hit = (not args.refresh and not part.is_symlink() and not checksum.is_symlink()
                   and part.is_file() and checksum.is_file()
                   and checksum.read_text(encoding="ascii", errors="replace") == digest(part))
            print("reuse" if hit else "render", repr(shot["id"]), start, end, flush=True)
            if hit:
                os.link(part, work / part.name)
                layout = verify(work / part.name, end - start, fps)
            else:
                props_file.write_text(json.dumps(props, allow_nan=False), encoding="utf-8")
                temp = work / part.name
                subprocess.run([
                    str(cli), "render", str(entry), args.composition, str(temp),
                    f"--frames={start}-{end - 1}", f"--props={props_file}", "--muted",
                    "--codec=h264", f"--scale={scale}", f"--crf={crf}",
                    "--concurrency=4", "--log=error"
                ], cwd=project, check=True, timeout=args.timeout)
                layout = verify(temp, end - start, fps)
                stamp = work / checksum.name
                stamp.write_text(digest(temp), encoding="ascii")
                os.link(temp, work / "publish.mp4")
                (work / "publish.mp4").replace(part)
                stamp.replace(checksum)
            if expected and layout != expected:
                raise ValueError("Incompatible segment dimensions, pixel format or time base")
            expected = layout
            manifest.append(f"file {part.name}\nduration {(end - start) / fps:.9f}\n")

        listing = work / "parts.txt"
        listing.write_text("".join(manifest), encoding="ascii")
        with TemporaryDirectory(dir=output.parent) as destination:
            result = Path(destination) / "result.mp4"
            command = ["ffmpeg", "-nostdin", "-v", "error", "-xerror", "-f", "concat",
                       "-safe", "1", "-i", str(listing)]
            if audio:
                if audio_start > 0:
                    command += ["-ss", f"{audio_start:.9f}"]
                command += ["-protocol_whitelist", "file", "-i", str(audio)]
            command += ["-map", "0:v:0", "-c:v", "copy"]
            if audio:
                command += ["-map", "1:a:0", "-af", "apad", "-c:a", "aac",
                            "-t", f"{selected_frames / fps:.9f}"]
            command += ["-movflags", "+faststart", str(result)]
            subprocess.run(command, check=True, timeout=args.timeout)
            verify(result, selected_frames, fps, bool(audio))
            if args.overwrite:
                result.replace(output)
            else:
                os.link(result, output)
    print(output)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", type=Path, required=True, help="Trusted project root")
    parser.add_argument("--entry", type=Path, required=True, help="Entry relative to project")
    parser.add_argument("--composition", required=True, help="Remotion composition ID")
    parser.add_argument("--timeline", type=Path, required=True, help="Timeline JSON file")
    parser.add_argument("--output", type=Path, required=True, help="Destination MP4")
    parser.add_argument("--mode", choices=["preview", "final"], default="preview")
    parser.add_argument("--audio", type=Path, help="Local soundtrack starting at frame zero")
    parser.add_argument("--shots", help="Comma-separated shot IDs to render (subset)")
    parser.add_argument("--max-seconds", type=float, help="Trial-render leading shots up to N seconds")
    parser.add_argument("--refresh", action="store_true", help="Rebuild all segments")
    parser.add_argument("--timeout", type=int, default=1800, help="Seconds per render or mux operation")
    parser.add_argument("--overwrite", action="store_true", help="Replace existing output")
    args = parser.parse_args()
    if args.timeout <= 0:
        parser.error("--timeout must be positive")
    if args.max_seconds is not None and args.max_seconds <= 0:
        parser.error("--max-seconds must be positive")
    try:
        render(args)
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        parser.exit(1, f"Render failed: {error}\n")


if __name__ == "__main__":
    main()
