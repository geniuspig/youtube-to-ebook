"""
YouTube to Ebook — Staged Zero-AI-Key CLI Orchestrator.

Subcommands:
  fetch   Fetch recent long-form videos & transcripts into a staging work directory.
  build   Package written Markdown articles from the work directory into EPUB/HTML/MD archives.
  status  Show channel count, processed video count, latest issue, and masked env readiness.
"""

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from dotenv import load_dotenv

from ebook_builder import build_issue
from get_transcripts import get_transcripts_for_videos
from get_videos import fetch_latest_videos, is_api_key_configured, load_channels
from send_email import is_gmail_configured, send_epub_email
from video_tracker import filter_new_videos, get_processed_count, mark_videos_processed

load_dotenv()

PROJECT_DIR = Path(__file__).resolve().parent


def cmd_fetch(args):
    work_dir = Path(args.work_dir)
    if not work_dir.is_absolute():
        work_dir = PROJECT_DIR / work_dir
    transcripts_dir = work_dir / "transcripts"
    articles_dir = work_dir / "articles"
    transcripts_dir.mkdir(parents=True, exist_ok=True)
    articles_dir.mkdir(parents=True, exist_ok=True)

    print("=" * 60)
    print("  YOUTUBE TO EBOOK · FETCH")
    print("=" * 60)
    print(f"已处理历史视频：{get_processed_count()} 条")

    videos = fetch_latest_videos(days=args.days, max_per_channel=args.max_per_channel)
    new_videos = filter_new_videos(videos)
    if args.limit and args.limit > 0:
        new_videos = new_videos[: args.limit]
        print(f"已应用 --limit {args.limit}，保留前 {len(new_videos)} 条。")

    ready = get_transcripts_for_videos(new_videos) if new_videos else []

    manifest_videos = []
    for v in ready:
        vid = v["video_id"]
        t_path = transcripts_dir / f"{vid}.txt"
        a_path = articles_dir / f"{vid}.md"
        t_path.write_text(v["transcript"], encoding="utf-8")
        manifest_videos.append({
            "video_id": vid,
            "title": v["title"],
            "channel": v["channel"],
            "channel_handle": v.get("channel_handle", ""),
            "published_at": v.get("published_at", ""),
            "description": v.get("description", ""),
            "url": v["url"],
            "video_source": v.get("source", ""),
            "transcript_source": v.get("transcript_source", ""),
            "transcript_chars": len(v["transcript"]),
            "transcript_file": str(t_path),
            "article_file": str(a_path),
        })

    manifest = {
        "fetched_at": datetime.now(timezone.utc).isoformat(),
        "days": args.days,
        "max_per_channel": args.max_per_channel,
        "work_dir": str(work_dir),
        "video_count": len(manifest_videos),
        "videos": manifest_videos,
    }
    manifest_path = work_dir / "manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    print("\n" + "=" * 60)
    print(f"完成：{len(manifest_videos)} 条视频已准备就绪")
    print(f"Manifest：{manifest_path}")
    print(f"写作规范：{PROJECT_DIR / 'prompts' / 'article_prompt.md'}")
    print("=" * 60)
    return 0


def cmd_build(args):
    work_dir = Path(args.work_dir)
    if not work_dir.is_absolute():
        work_dir = PROJECT_DIR / work_dir
    manifest_path = work_dir / "manifest.json"
    if not manifest_path.exists():
        print(f"✗ 找不到 manifest.json：{manifest_path}", file=sys.stderr)
        return 1

    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    articles = []
    for item in manifest.get("videos", []):
        a_path = Path(item["article_file"])
        if not a_path.exists():
            print(f"  ⏭ 跳过（未找到文章）：{a_path.name}")
            continue
        md_text = a_path.read_text(encoding="utf-8").strip()
        if not md_text:
            print(f"  ⏭ 跳过（文章为空）：{a_path.name}")
            continue
        entry = dict(item)
        entry["article_md"] = md_text
        articles.append(entry)

    if not articles:
        print("✗ 没有可打包的文章 Markdown 文件。", file=sys.stderr)
        return 1

    result = build_issue(articles, issue_title=args.title)
    if not args.no_mark_processed:
        mark_videos_processed(articles)

    if args.send_email:
        html_content = Path(result["html_path"]).read_text(encoding="utf-8")
        send_epub_email(result["epub_path"], html_content, articles, issue_title=result["title"])

    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


def cmd_status(_args):
    channels = load_channels()
    supadata_set = bool(os.getenv("SUPADATA_API_KEY", "").strip() and "your_" not in os.getenv("SUPADATA_API_KEY", "").lower())
    anthropic_set = bool(os.getenv("ANTHROPIC_API_KEY", "").strip() and "your_" not in os.getenv("ANTHROPIC_API_KEY", "").lower())
    newsletters_dir = PROJECT_DIR / "newsletters"
    archives = sorted(newsletters_dir.glob("newsletter_*.json"), reverse=True) if newsletters_dir.exists() else []
    status = {
        "channels_count": len(channels),
        "processed_videos_count": get_processed_count(),
        "archives_count": len(archives),
        "latest_archive": archives[0].name if archives else None,
        "env": {
            "YOUTUBE_API_KEY": "configured" if is_api_key_configured() else "not set (RSS fallback active)",
            "SUPADATA_API_KEY": "configured" if supadata_set else "not set (free engines only)",
            "GMAIL": "configured" if is_gmail_configured() else "not set (optional)",
            "ANTHROPIC_API_KEY": "configured" if anthropic_set else "not set (zero-key mode)",
        },
    }
    print(json.dumps(status, indent=2, ensure_ascii=False))
    return 0


def main():
    parser = argparse.ArgumentParser(description="YouTube to Ebook staged CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    p_fetch = sub.add_parser("fetch", help="Fetch recent long-form videos & transcripts")
    p_fetch.add_argument("--days", type=int, default=7, help="Lookback window in days (default: 7)")
    p_fetch.add_argument("--max-per-channel", type=int, default=3, help="Max videos per channel (default: 3)")
    p_fetch.add_argument("--limit", type=int, default=0, help="Global cap on videos to fetch transcripts for (0 = no cap)")
    p_fetch.add_argument("--work-dir", default="work/latest", help="Staging directory")
    p_fetch.set_defaults(func=cmd_fetch)

    p_build = sub.add_parser("build", help="Package Markdown articles into EPUB/HTML/MD archive")
    p_build.add_argument("--work-dir", default="work/latest", help="Staging directory")
    p_build.add_argument("--title", default=None, help="Custom issue title")
    p_build.add_argument("--send-email", action="store_true", help="Also email the EPUB via Gmail SMTP")
    p_build.add_argument("--no-mark-processed", action="store_true", help="Do not update processed_videos.json")
    p_build.set_defaults(func=cmd_build)

    p_status = sub.add_parser("status", help="Show repo & env readiness")
    p_status.set_defaults(func=cmd_status)

    args = parser.parse_args()
    raise SystemExit(args.func(args))


if __name__ == "__main__":
    main()
