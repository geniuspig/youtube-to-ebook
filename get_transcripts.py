"""
Part 2: Extract Transcripts from YouTube Videos.
Default fallback chain (TRANSCRIPT_PROVIDER=auto):
  - When SUPADATA_API_KEY is configured: Supadata -> youtube-transcript-api -> yt-dlp
  - Otherwise: youtube-transcript-api -> yt-dlp
Set TRANSCRIPT_PROVIDER=free (or local) to prioritize free engines first.
"""

import html
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import requests
from dotenv import load_dotenv

load_dotenv()

SUPADATA_TRANSCRIPT_URL = "https://api.supadata.ai/v1/transcript"
PREFERRED_LANGUAGES = ["en", "en-US", "en-GB", "zh-Hans", "zh-CN", "zh-Hant", "zh"]


def _is_supadata_configured():
    key = os.getenv("SUPADATA_API_KEY", "").strip()
    return bool(key and "your_" not in key.lower())


def fetch_via_youtube_transcript_api(video_id):
    """Fetch transcript using youtube-transcript-api (v1.x instance API)."""
    try:
        from youtube_transcript_api import YouTubeTranscriptApi
    except ImportError:
        return None, "youtube-transcript-api not installed"

    try:
        ytt_api = YouTubeTranscriptApi()
        transcript = None
        try:
            transcript = ytt_api.fetch(video_id, languages=PREFERRED_LANGUAGES)
        except Exception:
            transcript_list = ytt_api.list(video_id)
            for item in transcript_list:
                transcript = item.fetch()
                break
        if not transcript:
            return None, "no transcript available"

        parts = []
        for entry in transcript:
            text = entry.text if hasattr(entry, "text") else entry.get("text", "")
            text = html.unescape(str(text)).replace("\n", " ").strip()
            if text:
                parts.append(text)
        joined = " ".join(parts).strip()
        if joined:
            return joined, None
        return None, "empty transcript"
    except Exception as exc:
        return None, str(exc)[:180]


def _parse_vtt_to_text(vtt_content):
    """Strip WebVTT headers, timestamps, HTML tags, and consecutive duplicate lines."""
    lines = []
    prev = ""
    for raw in vtt_content.splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith(("WEBVTT", "Kind:", "Language:", "NOTE", "STYLE")):
            continue
        if "-->" in line or re.match(r"^\d+$", line):
            continue
        line = re.sub(r"<[^>]+>", "", line)
        line = html.unescape(line).strip()
        if not line or line == prev:
            continue
        if prev and line.startswith(prev):
            lines[-1] = line
        else:
            lines.append(line)
        prev = line
    return re.sub(r"\s+", " ", " ".join(lines)).strip()


def fetch_via_yt_dlp(video_id):
    """Fetch subtitles using yt-dlp into a temporary directory."""
    url = f"https://www.youtube.com/watch?v={video_id}"
    with tempfile.TemporaryDirectory() as tmpdir:
        out_tmpl = str(Path(tmpdir) / "%(id)s.%(ext)s")
        cmd = [
            sys.executable, "-m", "yt_dlp",
            "--skip-download",
            "--no-warnings",
            "--write-auto-sub",
            "--write-sub",
            "--sub-langs", "en.*,en,zh-Hans,zh.*",
            "--sub-format", "vtt",
            "-o", out_tmpl,
            url,
        ]
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
        except subprocess.TimeoutExpired:
            return None, "yt-dlp timed out"
        except Exception as exc:
            return None, str(exc)[:180]

        vtt_files = sorted(Path(tmpdir).glob("*.vtt"))
        if not vtt_files:
            err = (proc.stderr or proc.stdout or "no subtitles found").strip()
            return None, err[:180]

        # Prefer English manual/auto subtitles if multiple files exist
        preferred = sorted(
            vtt_files,
            key=lambda p: (0 if ".en" in p.name else 1, len(p.name)),
        )[0]
        text = _parse_vtt_to_text(preferred.read_text(encoding="utf-8", errors="ignore"))
        if text:
            return text, None
        return None, "parsed vtt was empty"


def fetch_via_supadata(video_id):
    """Optional cloud fallback: fetch transcript via Supadata API."""
    api_key = os.getenv("SUPADATA_API_KEY", "").strip()
    if not _is_supadata_configured():
        return None, "SUPADATA_API_KEY not configured"

    try:
        resp = requests.get(
            SUPADATA_TRANSCRIPT_URL,
            params={"url": f"https://www.youtube.com/watch?v={video_id}", "text": "true"},
            headers={"x-api-key": api_key},
            timeout=60,
        )
        if resp.status_code == 200:
            data = resp.json()
            if data.get("content"):
                return str(data["content"]).strip(), None
            segments = data.get("transcript") or []
            if segments:
                joined = " ".join(seg.get("text", "") for seg in segments).strip()
                if joined:
                    return joined, None
            return None, "empty supadata response"
        return None, f"supadata HTTP {resp.status_code}"
    except Exception as exc:
        return None, str(exc)[:180]


def get_transcript(video_id):
    """
    Fetch transcript with automatic engine fallback.
    Returns (transcript_text, source_name) or (None, None).
    """
    provider = os.getenv("TRANSCRIPT_PROVIDER", "auto").strip().lower()
    if provider in ("free", "local"):
        chain = [
            ("youtube_transcript_api", fetch_via_youtube_transcript_api),
            ("yt_dlp", fetch_via_yt_dlp),
            ("supadata", fetch_via_supadata),
        ]
    elif provider == "supadata" or (provider == "auto" and _is_supadata_configured()):
        chain = [
            ("supadata", fetch_via_supadata),
            ("youtube_transcript_api", fetch_via_youtube_transcript_api),
            ("yt_dlp", fetch_via_yt_dlp),
        ]
    else:
        chain = [
            ("youtube_transcript_api", fetch_via_youtube_transcript_api),
            ("yt_dlp", fetch_via_yt_dlp),
            ("supadata", fetch_via_supadata),
        ]

    errors = []
    for name, fn in chain:
        if name == "supadata" and not _is_supadata_configured():
            continue
        text, err = fn(video_id)
        if text:
            return text, name
        errors.append(f"{name}: {err}")

    if errors:
        print(f"    ✗ 所有字幕引擎均失败 → {' | '.join(errors)}")
    return None, None


def get_transcripts_for_videos(videos, delay=1.5):
    """Fetch transcripts for a list of video dicts and keep only those with text."""
    print("\n开始提取视频字幕（自动双引擎兜底）...\n" + "=" * 60)
    ready = []
    for i, video in enumerate(videos):
        print(f"[{i + 1}/{len(videos)}] {video['title'][:60]}...")
        text, source = get_transcript(video["video_id"])
        if text:
            video["transcript"] = text
            video["transcript_source"] = source
            words = len(text.split())
            print(f"    ✓ 成功（{source}，约 {words} 词 / {len(text)} 字符）")
            ready.append(video)
        else:
            video["transcript"] = None
            video["transcript_source"] = None
        if i < len(videos) - 1 and delay > 0:
            time.sleep(delay)

    print("=" * 60)
    print(f"字幕提取完成：{len(ready)} / {len(videos)} 条可用。")
    return ready


if __name__ == "__main__":
    sample_id = sys.argv[1] if len(sys.argv) > 1 else "dQw4w9WgXcQ"
    txt, src = get_transcript(sample_id)
    if txt:
        print(f"OK via {src}: {len(txt)} chars\n{txt[:240]}...")
    else:
        print("FAILED to fetch transcript")
