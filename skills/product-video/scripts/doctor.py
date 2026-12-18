import argparse
import json
import plistlib
import shutil
from pathlib import Path
from catalog import search, source_root


def _parse_version(version: str | None) -> tuple[int, ...]:
    if not version:
        return ()
    parts = []
    for item in version.strip().split("."):
        digits = "".join(ch for ch in item if ch.isdigit())
        if not digits:
            break
        parts.append(int(digits))
    return tuple(parts)


def _jianying_status() -> tuple[bool, str | None, bool]:
    for folder in (Path("/Applications"), Path.home() / "Applications"):
        app = folder / "VideoFusion-macOS.app"
        if not app.is_dir():
            continue
        version = None
        plist = app / "Contents/Info.plist"
        if plist.is_file():
            try:
                with plist.open("rb") as fh:
                    info = plistlib.load(fh)
                raw = info.get("CFBundleShortVersionString")
                version = str(raw).strip() if raw else None
            except Exception:
                version = None
        return True, version, _parse_version(version) >= (11, 9, 1)
    return False, None, False


def main():
    parser = argparse.ArgumentParser(description="只读检测视频工具与可选技能，不安装或执行它们")
    parser.add_argument("--project", required=True, type=Path)
    parser.add_argument("--skills-dir", action="append", default=[], type=Path)
    args = parser.parse_args()
    if not args.project.is_dir():
        parser.error("项目目录不存在")
    roots = [*args.skills_dir, Path(__file__).parent.parent.parent,
             Path.home() / ".config/magpie/library/skills",
             Path.home() / ".agents/skills",
             Path.home() / ".claude/skills",
             Path.home() / ".codex/skills"]
    folders = [folder for root in roots for folder in (root, root / "magpie-skills/.skills")]
    optional = ("lemo-opuscar", "video-shotcraft", "remotion-best-practices",
                "hybrid-keynote-video", "zh-keynote-voiceover", "jianying-create")
    skills = {name: any((folder / name / "SKILL.md").is_file() for folder in folders)
              for name in optional}
    tools = {name: bool(shutil.which(name)) for name in ("ffprobe", "ffmpeg", "node", "npm", "swift")}
    tools["remotion"] = (args.project / "node_modules/remotion/package.json").is_file()
    tools["hyperframes"] = bool(shutil.which("hyperframes")) or (
        args.project / "node_modules/hyperframes/package.json").is_file()
    tools["manim"] = bool(shutil.which("manim")) or any(
        (args.project / ".venv" / folder / executable).is_file()
        for folder, executable in (("bin", "manim"), ("Scripts", "manim.exe")))
    tools["blender"] = bool(shutil.which("blender")) or any(
        (folder / "Blender.app").is_dir() for folder in
        (Path("/Applications"), Path.home() / "Applications"))
    tools["openscreen"] = bool(shutil.which("openscreen")) or any(
        (folder / "Openscreen.app").is_dir() for folder in
        (Path("/Applications"), Path.home() / "Applications"))
    tools["mlx_audio_stt"] = bool(shutil.which("mlx_audio.stt.generate"))
    tools["mlx_whisper"] = bool(shutil.which("mlx_whisper"))
    tools["editroom"] = any(
        (folder / "Editroom.app").is_dir() for folder in
        (Path("/Applications"), Path.home() / "Applications"))
    jy_installed, jy_version, jy_ready = _jianying_status()
    tools["jianying"] = jy_installed
    tools["jianying_version"] = jy_version
    tools["jianying_mcp_ready"] = jy_ready
    catalog = search(source_root(), "all", "", 0)
    index = search(source_root(), "tools", "", 0)
    summary = {key: index[key] for key in ("snapshot_date", "tested", "benchmarks", "security_summary")
               if key in index}
    print(json.dumps({"tools": tools, "skills": skills, "catalog": catalog["counts"] | index["counts"],
                      "catalog_errors": catalog["errors"] | index["errors"],
                      "tool_catalog": summary}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
