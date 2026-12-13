import argparse
import json
import shutil
from pathlib import Path
from catalog import search, source_root


def main():
    parser = argparse.ArgumentParser(description="只读检测视频工具与可选技能，不安装或执行它们")
    parser.add_argument("--project", required=True, type=Path)
    parser.add_argument("--skills-dir", action="append", default=[], type=Path)
    args = parser.parse_args()
    if not args.project.is_dir():
        parser.error("项目目录不存在")
    roots = [*args.skills_dir, Path(__file__).parent.parent.parent,
             Path.home() / ".agents/skills"]
    folders = [folder for root in roots for folder in (root, root / "magpie-skills/.skills")]
    optional = ("lemo-opuscar", "video-shotcraft", "remotion-best-practices",
                "hybrid-keynote-video", "zh-keynote-voiceover")
    skills = {name: any((folder / name / "SKILL.md").is_file() for folder in folders)
              for name in optional}
    tools = {name: bool(shutil.which(name)) for name in ("ffprobe", "ffmpeg", "node", "npm")}
    tools["remotion"] = (args.project / "node_modules/remotion/package.json").is_file()
    tools["openscreen"] = bool(shutil.which("openscreen")) or any(
        (folder / "Openscreen.app").is_dir() for folder in
        (Path("/Applications"), Path.home() / "Applications"))
    catalog = search(source_root(), "all", "", 0)
    print(json.dumps({"tools": tools, "skills": skills, "catalog": catalog["counts"],
                      "catalog_errors": catalog["errors"]}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
