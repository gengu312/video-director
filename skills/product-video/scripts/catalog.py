"""Read optional local style and case indexes. Never execute their content."""
import argparse
import csv
import json
import os
import re
from collections import Counter
from pathlib import Path


SOURCES = {
    "lemo": ("lemo-opuscar", "styles/*/style.json"),
    "mg": ("mg-styles-15", "prompts/*.md"),
    "yihui": ("awesome-opus5-5-videos", "data/videos.json"),
    "atlas": ("awesome-claude-5-5-videos", "data/collection-index.csv"),
    "joe": ("opus-video-prompts", "cases.json"),
}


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


def search(root, category, query, limit):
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
                heading = f"{title} {key}".casefold()
                full = f"{heading} {body.casefold()}"
                score = sum(3 if term in heading else int(term in full) for term in terms)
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
    parser = argparse.ArgumentParser(description="离线检索本地风格与案例，空格分隔多个候选词")
    parser.add_argument("kind", choices=("styles", "cases", "all"))
    parser.add_argument("query", nargs="?", default="")
    parser.add_argument("--root", type=Path, default=source_root())
    parser.add_argument("--limit", type=int, default=6)
    args = parser.parse_args()
    if args.limit < 0:
        parser.error("limit 必须非负")
    print(json.dumps(search(args.root, args.kind, args.query, args.limit), ensure_ascii=False, indent=2))
