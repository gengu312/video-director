"""Local review index. Never read or write a project's source files."""
import argparse
import hashlib
import json
import os
import re
import sqlite3
import sys
import unicodedata
from pathlib import Path


KINDS = ("promo", "tutorial", "explainer", "social", "edit")
FIXES = {
    "duration": "按实际音视频总时长验收限时版本，配音超长先精简文案。",
    "size": "导出前核对目标宽高及横竖屏方向，切换画幅后重新排版。",
    "fps": "交付前核对实际帧率，避免模板默认值覆盖目标规格。",
    "audio": "要求有声时先核对音轨，再试听旁白与配乐。",
    "freeze": "避免画面长时间完全静止，超过阈值时增加推镜、状态变化或切镜。",
    "blank": "排查转场或素材缺失导致的意外纯黑/空白帧，渲染前复核起止画面。",
    "audio_level": "导出前核对音轨实际响度与音画时长一致，防止空音轨、爆音或音画漂移。",
    "faststart": "面向网页或平台交付的 MP4 导出时加 -movflags +faststart，确保 moov 在前秒开播放。",
    "flicker": "渲染前排查相邻帧剧烈明暗跳变，固定随机种子与过渡插值。",
    "captions": "单条字幕控制在手机易读字数与语速内，并核对字幕不越出片尾。",
}


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def project_id(project):
    root = Path(project).resolve(strict=True)
    if not root.is_dir():
        raise ValueError("项目必须是已有目录")
    return digest(str(root))


def connect():
    folder = Path(os.environ.get("VIDEO_DIRECTOR_HOME") or
                  Path.home() / ".local/share/video-director").expanduser().resolve()
    if folder.is_relative_to(Path(__file__).resolve().parents[1]):
        raise ValueError("私有库必须在技能目录外")
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    database = folder / "reviews.sqlite3"
    if not database.exists():
        database.touch(mode=0o600, exist_ok=True)
    connection = sqlite3.connect(database, timeout=10)
    connection.executescript("""
        CREATE TABLE IF NOT EXISTS pending (
            task TEXT PRIMARY KEY, issues TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS lessons (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            scope TEXT, kind TEXT, category TEXT, key TEXT, text TEXT,
            UNIQUE(scope, kind, category, key)
        );
        CREATE TABLE IF NOT EXISTS evidence (
            scope TEXT, kind TEXT, category TEXT, key TEXT, project TEXT,
            PRIMARY KEY(scope, kind, category, key, project)
        );
    """)
    return connection


def save(connection, project, kind, category, text, shared=False):
    text = " ".join(unicodedata.normalize("NFKC", text).split())
    if not 5 <= len(text) <= 200 or re.search(
            r"[/\\@`]|https?:|[0-9]{7,}|(?:token|secret|password|api[_ -]?key)\s*[:=]", text, re.I):
        raise ValueError("只接受 5 至 200 字的脱敏短句，请移除路径、联系方式和凭证")
    key = digest(re.sub(r"[\s。！？，,]+", "", text.casefold()).rstrip("."))
    scope = "shared" if shared else project
    values = (scope, kind, category, key)
    connection.execute("INSERT OR IGNORE INTO lessons(scope,kind,category,key,text) VALUES (?,?,?,?,?)",
                       (*values, text))
    connection.execute("INSERT OR IGNORE INTO evidence VALUES (?,?,?,?,?)", (*values, project))


def record_check(args, issues):
    project = project_id(args.project)
    task = digest(json.dumps([project, args.review, str(Path(args.file).resolve()),
                              args.size, str(args.fps), args.max_seconds, args.audio,
                              getattr(args, "max_freeze", None),
                              getattr(args, "max_blank", None),
                              bool(getattr(args, "check_audio_level", False)),
                              bool(getattr(args, "check_faststart", False)),
                              bool(getattr(args, "check_flicker", False)),
                              bool(getattr(args, "timeline", None) or getattr(args, "srt", None))]))
    with connect() as connection:
        connection.execute("BEGIN IMMEDIATE")
        row = connection.execute("SELECT issues FROM pending WHERE task=?", (task,)).fetchone()
        previous = set(json.loads(row[0])) if row else set()
        if issues:
            connection.execute("INSERT OR REPLACE INTO pending VALUES (?,?)",
                               (task, json.dumps(sorted(previous.union(issues)))))
        elif previous:
            recorded = []
            for issue in sorted(previous):
                tip = FIXES.get(issue)
                if tip:
                    save(connection, project, args.review, "check", tip, True)
                    recorded.append(issue)
            connection.execute("DELETE FROM pending WHERE task=?", (task,))
            if recorded:
                print("已复盘修复项并去重", ", ".join(recorded))


def recall(connection, project, kind):
    rows = connection.execute("""
        SELECT lessons.rowid, scope, category, text, count(*) AS projects
        FROM lessons JOIN evidence USING(scope, kind, category, key)
        WHERE scope IN ('shared', ?) AND kind=?
        GROUP BY scope, kind, category, key
        ORDER BY scope='shared', projects DESC, lessons.rowid DESC
    """, (project, kind))
    return [{"id": number, "scope": "通用" if scope == "shared" else "本项目", "type": category,
             "projects": count, "tip": text} for number, scope, category, text, count in rows]


def main():
    parser = argparse.ArgumentParser(description="按项目和视频类型读写本机复盘")
    parser.add_argument("action", choices=("recall", "learn", "forget"))
    parser.add_argument("kind", choices=KINDS)
    parser.add_argument("--project", required=True)
    parser.add_argument("--category", choices=("recipe", "tip", "preference", "retention", "antipattern"), default="tip")
    parser.add_argument("--generalized", action="store_true", help="已抽象为不含项目事实的通用经验")
    parser.add_argument("--id", type=int, help="删除指定编号的记录，通用条目需同时指定 --generalized")
    args = parser.parse_args()
    project = project_id(args.project)
    with connect() as connection:
        if args.action == "learn":
            save(connection, project, args.kind, args.category, sys.stdin.read(2048), args.generalized)
        if args.action == "forget":
            connection.execute("BEGIN IMMEDIATE")
            scope = "shared" if args.generalized else project
            row = connection.execute(
                "SELECT scope, kind, category, key FROM lessons WHERE rowid=? AND scope=? AND kind=?",
                (args.id, scope, args.kind)).fetchone()
            if not row:
                raise ValueError("该范围内没有此编号")
            connection.execute("DELETE FROM evidence WHERE scope=? AND kind=? AND category=? AND key=?", row)
            connection.execute("DELETE FROM lessons WHERE rowid=?", (args.id,))
        print(json.dumps(recall(connection, project, args.kind), ensure_ascii=False, indent=2))


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, sqlite3.Error) as error:
        raise SystemExit(str(error)) from error
