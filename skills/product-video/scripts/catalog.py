"""Read optional local style, case and tool indexes. Never execute their content."""
import argparse
import csv
import json
import os
import re
from collections import Counter
from datetime import date
from pathlib import Path


SOURCES = {
    "lemo": ("lemo-opuscar", "styles/*/style.json"),
    "mg": ("mg-styles-15", "prompts/*.md"),
    "yihui": ("awesome-opus5-5-videos", "data/videos.json"),
    "atlas": ("awesome-claude-5-5-videos", "data/collection-index.csv"),
    "joe": ("opus-video-prompts", "cases.json"),
}
TOOL_CATEGORIES = ("general", "promo", "explainer", "editing", "shorts",
                   "avatar", "story", "motion", "craft", "music")


def source_root():
    location = os.environ.get("VIDEO_DIRECTOR_SOURCES", "~/.local/share/video-director/sources")
    return Path(location).expanduser()


def records(name, folder, pattern):
    for path in sorted(folder.glob(pattern)):
        if not path.is_file() or path.stat().st_size > 16_000_000:
            continue
        if name == "mg":
            title = path.read_text(encoding="utf-8").splitlines()[0].lstrip("# ")
            yield path.stem, title, path.stem, str(path)
        elif name == "lemo":
            if path.parent.name.startswith("_"):
                continue
            item = json.loads(path.read_text(encoding="utf-8"))
            style = path.with_name("STYLE.md")
            if style.is_file():
                yield path.parent.name, item["cn"] + " · " + item["en"], json.dumps(
                    item, ensure_ascii=False), str(style)
        else:
            with path.open(encoding="utf-8-sig") as stream:
                rows = csv.DictReader(stream) if name == "atlas" else json.load(stream)
                for item in rows:
                    url = item.get("source_url") or item.get("post_url") or item.get("url", "")
                    status = re.match(r"https://(?:www\.)?(?:twitter|x)\.com/\w+/status/(\d+)", url)
                    if not status and not re.fullmatch(r"https://[\w.-]+/[^\s]+", url):
                        continue
                    title = item.get("title_zh") or item.get("title") or item.get("slug", "")
                    category = item.get("category") or item.get("primary_path", "")
                    yield (status[1] if status else url + title), f"{category} · {title}", json.dumps(
                        item, ensure_ascii=False), status[0] if status else url


def match_score(terms, heading, body):
    heading = heading.casefold()
    full = f"{heading} {body.casefold()}"
    return sum(3 if term in heading else int(term in full) for term in terms)


def search_tools(root, query, limit, category=None, tested=False):
    folder = root / "GPT-code-video-skills"
    path = folder / "resources/skills_catalog.json"
    manuals = folder / "references"
    report = {"counts": {"tools": 0}, "errors": {}, "matches": 0, "results": []}
    terms = query.casefold().split()
    try:
        if not path.is_file():
            return report
        if path.stat().st_size > 16_000_000:
            raise ValueError("工具目录超过 16 MB")
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        snapshot = date.fromisoformat(data["snapshot_date"]).isoformat()
        guides = {}
        for group in data["categories"]:
            kind = group["id"]
            filename = group["file"]
            if kind not in TOOL_CATEGORIES or not re.fullmatch(r"(?:0[1-9]|10)-[a-z0-9-]+\.md", filename):
                raise ValueError("工具分类或手册文件名无效")
            guide = manuals / filename
            guides[kind] = str(guide) if guide.is_file() else None

        rows = data["skills"]
        benchmarks = data["tested_benchmarks"]
        if not isinstance(rows, list) or not isinstance(benchmarks, list):
            raise ValueError("工具或基准列表无效")
        ranked = []
        grades = Counter()
        for item in rows:
            kind = item["kind"]
            grade = item["security_grade"]
            reference = item["url"]
            if (kind not in guides or not isinstance(item["tested"], bool)
                    or not isinstance(grade, str) or not grade
                    or not re.fullmatch(r"https://github\.com/[\w./-]+", reference)):
                raise ValueError("工具分类、实测标记、风险等级或链接无效")
            grades[grade] += 1
            if (category and category != kind) or (tested and not item["tested"]):
                continue
            title = item["id"] + " · " + item["description_zh"]
            score = match_score(terms, title, f"{kind} {item.get('description_en', '')}")
            if terms and not score:
                continue
            ranked.append((score, {"source": "tools", "title": title[:160], "reference": reference,
                                   "category": kind, "manual": guides[kind], "security_grade": grade,
                                   "tested": item["tested"], "benchmark": item.get("benchmark")}))
        ranked.sort(key=lambda row: -row[0])
        overview = manuals / "00-benchmarks-and-opus-showcase.md"
        report.update(counts={"tools": len(rows)}, snapshot_date=snapshot,
                      benchmark_manual=str(overview) if overview.is_file() else None,
                      benchmarks=len(benchmarks), tested=sum(item["tested"] for item in rows),
                      security_summary=dict(grades), matches=len(ranked),
                      results=[item for _, item in ranked[:limit]])
    except (ValueError, OSError, KeyError, TypeError, AttributeError, RecursionError) as error:
        report["errors"]["tools"] = str(error)
    return report


def search(root, category, query, limit, *, tool_category=None, tested=False):
    if category == "tools":
        return search_tools(root, query, limit, tool_category, tested)
    terms = query.casefold().split()
    counts = Counter()
    results = {}
    errors = {}
    for name, (repo, pattern) in SOURCES.items():
        style = name in ("lemo", "mg")
        if category != "all" and category != ("styles" if style else "cases"):
            continue
        counts[name] = 0
        try:
            for key, title, body, location in records(name, root / repo, pattern):
                counts[name] += 1
                score = match_score(terms, f"{title} {key}", body)
                if not score and terms:
                    continue
                uid = (name if style else "post", key)
                if uid not in results or results[uid][0] < score:
                    results[uid] = (score, {"source": name, "title": title[:160], "reference": location})
        except (ValueError, OSError, KeyError, IndexError, TypeError, AttributeError, csv.Error) as error:
            errors[name] = str(error)
    ranked = sorted(results.values(), key=lambda row: -row[0])
    return {"counts": dict(counts), "errors": errors, "matches": len(ranked),
            "results": [item for _, item in ranked[:limit]]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="离线检索风格、案例或工具，all 仅含风格和案例")
    parser.add_argument("kind", choices=("styles", "cases", "all", "tools"))
    parser.add_argument("query", nargs="?", default="")
    parser.add_argument("--category", choices=TOOL_CATEGORIES, help="仅 tools，按工具分类筛选")
    parser.add_argument("--tested", action="store_true", help="仅 tools，只看上游标记为实测的工具")
    parser.add_argument("--root", type=Path, default=source_root())
    parser.add_argument("--limit", type=int, default=6)
    args = parser.parse_intermixed_args()
    if args.limit < 0:
        parser.error("limit 必须非负")
    if args.kind != "tools" and (args.category or args.tested):
        parser.error("--category 和 --tested 仅适用于 tools")
    print(json.dumps(search(args.root, args.kind, args.query, args.limit,
                            tool_category=args.category, tested=args.tested), ensure_ascii=False, indent=2))
