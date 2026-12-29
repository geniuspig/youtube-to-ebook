"""
Optional Legacy API Helper: Transform a transcript into an article via Anthropic Claude API.
Not required in the default zero-AI-key Antigravity automation workflow.
"""

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

PROMPT_FILE = Path(__file__).resolve().parent / "prompts" / "article_prompt.md"


def load_prompt_template():
    """Load writing instructions from prompts/article_prompt.md."""
    if PROMPT_FILE.exists():
        return PROMPT_FILE.read_text(encoding="utf-8")
    return "请将以下 YouTube 视频字幕改写为独立、深度、流畅的中文杂志长文（Clean Markdown）。"


def write_article(video):
    """Generate one article using Anthropic API (requires ANTHROPIC_API_KEY)."""
    api_key = os.getenv("ANTHROPIC_API_KEY", "").strip()
    if not api_key or "your_" in api_key.lower():
        raise RuntimeError("ANTHROPIC_API_KEY is not configured. Use Antigravity agent mode for zero-key writing.")

    import anthropic

    client = anthropic.Anthropic(api_key=api_key)
    instructions = load_prompt_template()
    prompt = f"""{instructions}

---

视频标题：{video.get('title', '')}
频道：{video.get('channel', '')}
发布时间：{video.get('published_at', '')}
视频链接：{video.get('url', '')}

视频简介：
{video.get('description', '')}

完整字幕：
{video.get('transcript', '')}
"""
    message = client.messages.create(
        model="claude-sonnet-4-20250514",
        max_tokens=8000,
        messages=[{"role": "user", "content": prompt}],
    )
    return message.content[0].text


def write_articles_for_videos(videos):
    """Generate articles for a list of videos via Claude API."""
    articles = []
    for video in videos:
        print(f"Writing article: {video['title'][:55]}...")
        try:
            article_md = write_article(video)
            if article_md:
                item = dict(video)
                item["article_md"] = article_md
                articles.append(item)
                print("  ✓ Done")
        except Exception as exc:
            print(f"  ✗ Failed: {exc}")
    return articles


if __name__ == "__main__":
    test_video = {
        "title": "Test Video",
        "channel": "Test Channel",
        "published_at": "2026-01-01T00:00:00+00:00",
        "description": "Sample description mentioning Anthropic and Claude.",
        "url": "https://youtube.com/watch?v=test",
        "transcript": "Hello everyone, today we discuss how AI agents turn video lectures into durable books.",
    }
    print(write_article(test_video))
