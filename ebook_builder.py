"""
Part 4: Build Chinese-Optimized EPUB, HTML Digest, and Markdown Archives.
Completely decoupled from email delivery so archival always succeeds locally.
"""

import html
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import markdown
from ebooklib import epub

try:
    WEEKLY_TZ = ZoneInfo("Asia/Shanghai")
except ZoneInfoNotFoundError:
    WEEKLY_TZ = timezone(timedelta(hours=8))


def format_weekly_title(dt=None):
    """Return the weekly Chinese issue title formatted as 'YYYY年第W周-AI长文周刊'."""
    target = dt.astimezone(WEEKLY_TZ) if (dt is not None and dt.tzinfo is not None) else (dt or datetime.now(WEEKLY_TZ))
    iso = target.isocalendar()
    return f"{iso.year}年第{iso.week}周-AI长文周刊"


def sanitize_filename(name):
    """Replace filesystem-unsafe characters while preserving CJK titles."""
    cleaned = re.sub(r'[\\/:*?"<>|\r\n]+', "-", (name or "").strip())
    cleaned = re.sub(r"-{2,}", "-", cleaned).strip(" .-")
    return cleaned or "AI长文周刊"


def _unique_stem(base_dir, stem):
    """Avoid overwriting an earlier issue built with the same weekly stem."""
    candidate = stem
    index = 2
    while any((base_dir / f"{candidate}{ext}").exists() for ext in (".epub", ".html", ".json")):
        candidate = f"{stem}_{index}"
        index += 1
    return candidate

EPUB_CSS = """
body {
    font-family: "PingFang SC", "Hiragino Sans GB", "Noto Serif SC", "Songti SC", Georgia, serif;
    line-height: 1.8;
    color: #1f2328;
    padding: 0.8em 1em;
    font-size: 1em;
}
h1 {
    font-size: 1.55em;
    line-height: 1.35;
    margin-top: 0.4em;
    margin-bottom: 0.6em;
    padding-bottom: 0.35em;
    border-bottom: 1.5px solid #d0d7de;
    color: #111827;
}
h2 {
    font-size: 1.25em;
    line-height: 1.4;
    margin-top: 1.6em;
    margin-bottom: 0.5em;
    color: #1f2937;
}
h3 {
    font-size: 1.08em;
    margin-top: 1.2em;
    color: #374151;
}
p {
    margin: 0.85em 0;
    text-align: justify;
}
blockquote {
    background: #f6f8fa;
    border-left: 4px solid #8c6d3f;
    margin: 1.2em 0;
    padding: 0.8em 1.1em;
    color: #333c48;
    font-size: 0.95em;
}
blockquote ul {
    margin: 0.4em 0 0.2em 1.2em;
    padding: 0;
}
ul, ol {
    margin: 0.7em 0;
    padding-left: 1.4em;
}
li {
    margin: 0.35em 0;
}
.cover {
    text-align: center;
    padding: 3em 1em;
}
.cover-tag {
    letter-spacing: 0.2em;
    font-size: 0.85em;
    color: #8c6d3f;
    text-transform: uppercase;
}
.cover-title {
    font-size: 1.9em;
    line-height: 1.35;
    border: none;
    margin: 0.6em 0;
}
.cover-meta {
    color: #57606a;
    font-size: 0.95em;
    margin-top: 1.2em;
}
.toc-card {
    border-bottom: 1px solid #e5e7eb;
    padding: 0.75em 0;
}
.toc-title {
    font-weight: bold;
    font-size: 1.05em;
    margin: 0 0 0.2em 0;
}
.toc-sub {
    color: #6b7280;
    font-size: 0.88em;
    margin: 0;
}
.source-banner {
    background: #f9f6f0;
    border-left: 3px solid #8c6d3f;
    padding: 0.7em 1em;
    margin-bottom: 1.4em;
    font-size: 0.88em;
    color: #4b5563;
}
.watch-link {
    margin-top: 2em;
    padding: 0.8em 1em;
    background: #f6f8fa;
    border-radius: 4px;
    font-size: 0.9em;
    word-break: break-all;
}
a {
    color: #1d4ed8;
    text-decoration: none;
}
"""


def extract_headline(article_md, fallback_title):
    """Extract the first Markdown H1 heading as the Chinese article headline."""
    for line in article_md.splitlines():
        stripped = line.strip()
        if stripped.startswith("# "):
            return stripped[2:].strip()
    return fallback_title


def _render_md(md_text):
    return markdown.markdown(md_text, extensions=["extra", "sane_lists"])


def _build_cover_xhtml(issue_title, date_display, articles):
    channels = []
    for a in articles:
        ch = a.get("channel", "")
        if ch and ch not in channels:
            channels.append(ch)
    channels_str = " · ".join(html.escape(c) for c in channels)
    return f"""<html>
<head><meta charset="utf-8"/><link rel="stylesheet" type="text/css" href="style/nav.css"/></head>
<body>
  <div class="cover">
    <p class="cover-tag">AI 长文周刊 · WEEKLY DIGEST</p>
    <h1 class="cover-title">{html.escape(issue_title)}</h1>
    <p class="cover-meta">{html.escape(date_display)} · 共 {len(articles)} 篇深度长文</p>
    <p class="cover-meta">{channels_str}</p>
  </div>
</body>
</html>"""


def _build_intro_xhtml(articles):
    items_html = []
    for idx, a in enumerate(articles, 1):
        headline = html.escape(a["headline"])
        ch = html.escape(a.get("channel", ""))
        orig = html.escape(a.get("title", ""))
        pub = html.escape((a.get("published_at") or "")[:10])
        meta = f"{ch}" + (f" · {pub}" if pub else "")
        items_html.append(
            f'<div class="toc-card">'
            f'<p class="toc-title"><a href="chapter_{idx}.xhtml">{idx}. {headline}</a></p>'
            f'<p class="toc-sub">{meta} ｜ 原标题：{orig}</p>'
            f'</div>'
        )
    return f"""<html>
<head><meta charset="utf-8"/><link rel="stylesheet" type="text/css" href="style/nav.css"/></head>
<body>
  <h1>本期导读</h1>
  {"".join(items_html)}
</body>
</html>"""


def create_html_digest(articles, issue_title, date_display):
    """Build a standalone Chinese-readable HTML digest."""
    sections = []
    for a in articles:
        body_html = _render_md(a["article_md"])
        url = html.escape(a.get("url", ""), quote=True)
        ch = html.escape(a.get("channel", ""))
        orig = html.escape(a.get("title", ""))
        pub = html.escape((a.get("published_at") or "")[:10])
        meta_tail = f" · {pub}" if pub else ""
        sections.append(f"""
        <article class="article">
            <div class="source-banner">来源频道：<strong>{ch}</strong>{meta_tail} ｜ 原视频：{orig}</div>
            <div class="article-content">{body_html}</div>
            <p class="watch-link"><a href="{url}">观看原视频：{url}</a></p>
        </article>""")

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8"/>
  <meta name="viewport" content="width=device-width, initial-scale=1"/>
  <title>{html.escape(issue_title)}</title>
  <style>
    body {{ max-width: 740px; margin: 0 auto; padding: 24px 18px; background: #faf9f6; {EPUB_CSS} }}
    .masthead {{ text-align: center; padding: 24px 0 18px; border-bottom: 2px solid #8c6d3f; margin-bottom: 28px; }}
    .masthead h1 {{ border: none; margin: 0; font-size: 2em; }}
    .masthead p {{ color: #6b7280; margin: 8px 0 0; text-align: center; }}
    .article {{ background: #fff; padding: 28px 30px; margin-bottom: 28px; border-radius: 8px;
                box-shadow: 0 1px 4px rgba(0,0,0,0.06); }}
  </style>
</head>
<body>
  <div class="masthead">
    <h1>{html.escape(issue_title)}</h1>
    <p>{html.escape(date_display)} · 共 {len(articles)} 篇深度长文</p>
  </div>
  {"".join(sections)}
</body>
</html>"""


def build_issue(articles, output_dir=None, issue_title=None):
    """
    Build EPUB, HTML digest, Markdown copies, and metadata JSON into newsletters/.
    Each item in `articles` requires: video_id, title, channel, url, article_md.
    """
    if not articles:
        raise ValueError("No articles provided to build_issue().")

    now = datetime.now(WEEKLY_TZ)
    date_iso = now.strftime("%Y-%m-%d")
    timestamp = now.strftime("%Y%m%d_%H%M%S")
    title = issue_title or format_weekly_title(now)

    base_dir = Path(output_dir) if output_dir else Path(__file__).resolve().parent / "newsletters"
    base_dir.mkdir(parents=True, exist_ok=True)
    stem = _unique_stem(base_dir, sanitize_filename(title))

    enriched = []
    for a in articles:
        item = dict(a)
        item["headline"] = item.get("headline") or extract_headline(item["article_md"], item["title"])
        enriched.append(item)

    book = epub.EpubBook()
    book.set_identifier(f"ai-weekly-digest-{timestamp}")
    book.set_title(title)
    book.set_language("zh-CN")
    book.add_author("AI长文周刊")

    nav_css = epub.EpubItem(
        uid="style_nav",
        file_name="style/nav.css",
        media_type="text/css",
        content=EPUB_CSS.encode("utf-8"),
    )
    book.add_item(nav_css)

    cover_page = epub.EpubHtml(title="封面", file_name="cover.xhtml", lang="zh-CN")
    cover_page.content = _build_cover_xhtml(title, date_iso, enriched)
    cover_page.add_item(nav_css)
    book.add_item(cover_page)

    intro_page = epub.EpubHtml(title="本期导读", file_name="intro.xhtml", lang="zh-CN")
    intro_page.content = _build_intro_xhtml(enriched)
    intro_page.add_item(nav_css)
    book.add_item(intro_page)

    chapters = []
    for idx, a in enumerate(enriched, 1):
        body_html = _render_md(a["article_md"])
        url = html.escape(a.get("url", ""), quote=True)
        ch = html.escape(a.get("channel", ""))
        orig = html.escape(a.get("title", ""))
        pub = html.escape((a.get("published_at") or "")[:10])
        meta_tail = f" · {pub}" if pub else ""
        ch_html = f"""<html>
<head><meta charset="utf-8"/><link rel="stylesheet" type="text/css" href="style/nav.css"/></head>
<body>
  <div class="source-banner">来源频道：<strong>{ch}</strong>{meta_tail} ｜ 原视频：{orig}</div>
  {body_html}
  <p class="watch-link">原视频链接：<a href="{url}">{url}</a></p>
</body>
</html>"""
        chap = epub.EpubHtml(
            title=f"{idx}. {a['headline'][:50]}",
            file_name=f"chapter_{idx}.xhtml",
            lang="zh-CN",
        )
        chap.content = ch_html
        chap.add_item(nav_css)
        book.add_item(chap)
        chapters.append(chap)

    book.toc = (cover_page, intro_page) + tuple(chapters)
    book.add_item(epub.EpubNcx())
    book.add_item(epub.EpubNav())
    book.spine = [cover_page, intro_page, "nav"] + chapters

    epub_name = f"{stem}.epub"
    epub_path = base_dir / epub_name
    epub.write_epub(str(epub_path), book)

    html_name = f"{stem}.html"
    html_path = base_dir / html_name
    html_content = create_html_digest(enriched, title, date_iso)
    html_path.write_text(html_content, encoding="utf-8")

    articles_dir = base_dir / f"{stem}_articles"
    articles_dir.mkdir(exist_ok=True)
    for a in enriched:
        safe_id = re.sub(r"[^a-zA-Z0-9_-]", "_", a.get("video_id", "article"))
        (articles_dir / f"{safe_id}.md").write_text(a["article_md"], encoding="utf-8")

    metadata = {
        "title": title,
        "date": date_iso,
        "timestamp": timestamp,
        "article_count": len(enriched),
        "channels": [a.get("channel", "") for a in enriched],
        "titles": [a.get("title", "") for a in enriched],
        "headlines": [a["headline"] for a in enriched],
        "video_ids": [a.get("video_id", "") for a in enriched],
        "html_file": html_name,
        "epub_file": epub_name,
        "articles_dir": articles_dir.name,
    }
    metadata_path = base_dir / f"{stem}.json"
    metadata_path.write_text(json.dumps(metadata, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    return {
        "title": title,
        "epub_path": str(epub_path),
        "html_path": str(html_path),
        "metadata_path": str(metadata_path),
        "articles_dir": str(articles_dir),
        "article_count": len(enriched),
    }
