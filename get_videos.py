"""
Part 1: Fetch Recent Long-Form Videos from YouTube Channels.
Reads @handles from channels.txt, filters by recent days and skips Shorts.
Primary engine: YouTube Data API v3 (YOUTUBE_API_KEY).
Fallback engine: Free YouTube RSS feed (no API key required).
"""

import os
import re
import time
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests
from dotenv import load_dotenv

load_dotenv()

PROJECT_DIR = Path(__file__).resolve().parent
DEFAULT_CHANNELS_FILE = PROJECT_DIR / "channels.txt"
REQUEST_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
    )
}
_CHANNEL_ID_CACHE = {}

DEFAULT_MIN_DURATION_SECONDS = 300
API_PLAYLIST_PAGE_SIZE = 50
API_MAX_PLAYLIST_PAGES = 3
_ISO_DURATION_RE = re.compile(
    r"^P(?:(?P<days>\d+)D)?(?:T(?:(?P<hours>\d+)H)?(?:(?P<minutes>\d+)M)?(?:(?P<seconds>\d+)S)?)?$"
)


def get_min_duration_seconds(override=None):
    """Return the minimum video duration threshold in seconds."""
    if override is not None:
        return max(0, int(override))
    raw = os.getenv("MIN_VIDEO_DURATION_SECONDS", "").strip()
    if not raw:
        return DEFAULT_MIN_DURATION_SECONDS
    try:
        value = int(raw)
    except ValueError:
        return DEFAULT_MIN_DURATION_SECONDS
    return value if value >= 0 else DEFAULT_MIN_DURATION_SECONDS


def parse_iso_duration_seconds(duration_str):
    """Parse an ISO-8601 YouTube duration string into integer seconds."""
    if not duration_str or not isinstance(duration_str, str):
        return None
    match = _ISO_DURATION_RE.match(duration_str.strip())
    if not match or not any(v is not None for v in match.groupdict().values()):
        return None
    days = int(match.group("days") or 0)
    hours = int(match.group("hours") or 0)
    minutes = int(match.group("minutes") or 0)
    seconds = int(match.group("seconds") or 0)
    return days * 86400 + hours * 3600 + minutes * 60 + seconds



def load_channels(channels_file=None):
    """Load YouTube @handles from channels.txt, ignoring blanks and # comments."""
    path = Path(channels_file) if channels_file else DEFAULT_CHANNELS_FILE
    if not path.exists():
        return []
    handles = []
    seen = set()
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.split("#", 1)[0].strip()
        if not line:
            continue
        handle = line if line.startswith("@") else f"@{line}"
        if handle not in seen:
            handles.append(handle)
            seen.add(handle)
    return handles


def is_api_key_configured(key=None):
    """Return True if YOUTUBE_API_KEY looks real (non-empty and not placeholder)."""
    val = key if key is not None else os.getenv("YOUTUBE_API_KEY", "")
    return bool(val and val.strip() and "your_" not in val.lower())


def parse_iso_datetime(value):
    """Parse an ISO-8601 timestamp string into a UTC-aware datetime."""
    if not value:
        return None
    normalized = value.strip().replace("Z", "+00:00")
    try:
        dt = datetime.fromisoformat(normalized)
    except ValueError:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def is_youtube_short(video_id):
    """Return True if https://www.youtube.com/shorts/<video_id> stays on /shorts/."""
    shorts_url = f"https://www.youtube.com/shorts/{video_id}"
    try:
        resp = requests.head(
            shorts_url,
            headers=REQUEST_HEADERS,
            allow_redirects=True,
            timeout=5,
        )
        return "/shorts/" in resp.url
    except requests.RequestException:
        return False


YOUTUBE_API_BASE = "https://www.googleapis.com/youtube/v3"


def _youtube_api_get(endpoint, api_key, params):
    """Perform a lightweight YouTube Data API v3 GET call with retry backoff."""
    query = dict(params)
    headers = {"X-Goog-Api-Key": api_key}
    last_exc = None
    for attempt in range(3):
        try:
            resp = requests.get(
                f"{YOUTUBE_API_BASE}/{endpoint}",
                params=query,
                headers=headers,
                timeout=15,
            )
            resp.raise_for_status()
            return resp.json()
        except requests.RequestException as exc:
            last_exc = exc
            if attempt < 2:
                time.sleep(1.5 * (attempt + 1))
    raise last_exc


def _fetch_video_durations(api_key, video_ids):
    """Batch-fetch video durations in seconds via YouTube Data API v3 videos.list."""
    ids = list(dict.fromkeys(vid for vid in video_ids if vid))
    durations = {}
    for i in range(0, len(ids), API_PLAYLIST_PAGE_SIZE):
        chunk = ids[i : i + API_PLAYLIST_PAGE_SIZE]
        try:
            resp = _youtube_api_get(
                "videos",
                api_key,
                {"part": "contentDetails", "id": ",".join(chunk)},
            )
        except Exception as exc:
            print(f"  ⚠ 批量查询视频时长失败（{str(exc)[:100]}），回退到 Shorts 链接检测...")
            continue
        for item in resp.get("items", []):
            vid = item.get("id")
            dur = parse_iso_duration_seconds(
                item.get("contentDetails", {}).get("duration", "")
            )
            if vid and dur is not None:
                durations[vid] = dur
    return durations


def fetch_channel_videos_api(
    api_key, channel_handle, cutoff_dt, max_per_channel=3, min_duration_seconds=None
):
    """Fetch recent long-form videos via YouTube Data API v3 uploads playlist."""
    handle = channel_handle.lstrip("@")
    ch_resp = _youtube_api_get("channels", api_key, {"part": "snippet,contentDetails", "forHandle": handle})
    items = ch_resp.get("items", [])
    if not items:
        return None, []

    channel = items[0]
    channel_name = channel["snippet"]["title"]
    uploads_id = channel["contentDetails"]["relatedPlaylists"]["uploads"]
    min_dur = get_min_duration_seconds(min_duration_seconds)

    results = []
    seen_ids = set()
    page_token = None

    for _ in range(API_MAX_PLAYLIST_PAGES):
        params = {
            "part": "snippet",
            "playlistId": uploads_id,
            "maxResults": API_PLAYLIST_PAGE_SIZE,
        }
        if page_token:
            params["pageToken"] = page_token
        pl_resp = _youtube_api_get("playlistItems", api_key, params)
        page_items = pl_resp.get("items", [])
        if not page_items:
            break

        candidates = []
        page_dates = []
        for item in page_items:
            snippet = item.get("snippet", {})
            video_id = snippet.get("resourceId", {}).get("videoId")
            pub_dt = parse_iso_datetime(snippet.get("publishedAt"))
            if pub_dt:
                page_dates.append(pub_dt)
            if not video_id or video_id in seen_ids:
                continue
            seen_ids.add(video_id)
            if pub_dt and pub_dt < cutoff_dt:
                continue
            candidates.append((video_id, snippet, pub_dt))

        if candidates:
            durations = _fetch_video_durations(
                api_key, [vid for vid, _, _ in candidates]
            )
            for video_id, snippet, pub_dt in candidates:
                dur = durations.get(video_id)
                if dur is not None:
                    if dur < min_dur:
                        continue
                elif is_youtube_short(video_id):
                    continue

                results.append({
                    "video_id": video_id,
                    "title": snippet.get("title", "").strip(),
                    "description": snippet.get("description", "").strip(),
                    "channel": channel_name,
                    "channel_handle": channel_handle,
                    "published_at": pub_dt.isoformat() if pub_dt else "",
                    "url": f"https://www.youtube.com/watch?v={video_id}",
                    "source": "youtube_api",
                    "duration_seconds": dur,
                })
                if len(results) >= max_per_channel:
                    break

        page_token = pl_resp.get("nextPageToken")
        if (
            len(results) >= max_per_channel
            or not page_token
            or (page_dates and page_dates[-1] < cutoff_dt)
        ):
            break

    return channel_name, results


def resolve_channel_id_from_handle(channel_handle):
    """Resolve a YouTube @handle to its UC... channel ID by reading channel HTML."""
    handle = channel_handle.lstrip("@")
    if handle in _CHANNEL_ID_CACHE:
        return _CHANNEL_ID_CACHE[handle]

    url = f"https://www.youtube.com/@{handle}"
    try:
        resp = requests.get(url, headers=REQUEST_HEADERS, timeout=10)
        resp.raise_for_status()
    except requests.RequestException:
        return None, None

    text = resp.text
    patterns = [
        r'"externalId":"(UC[a-zA-Z0-9_-]{20,})"',
        r'<meta itemprop="identifier" content="(UC[a-zA-Z0-9_-]{20,})"',
        r'<link rel="canonical" href="https://www\.youtube\.com/channel/(UC[a-zA-Z0-9_-]{20,})"',
    ]
    channel_id = None
    for pat in patterns:
        match = re.search(pat, text)
        if match:
            channel_id = match.group(1)
            break

    title_match = re.search(r'<meta property="og:title" content="([^"]+)"', text)
    channel_name = title_match.group(1) if title_match else channel_handle

    if channel_id:
        _CHANNEL_ID_CACHE[handle] = (channel_id, channel_name)
    return channel_id, channel_name


def fetch_channel_videos_rss(channel_handle, cutoff_dt, max_per_channel=3):
    """Fallback: fetch recent long-form videos via YouTube public Atom RSS feed."""
    channel_id, fallback_name = resolve_channel_id_from_handle(channel_handle)
    if not channel_id:
        return None, []

    feed_url = f"https://www.youtube.com/feeds/videos.xml?channel_id={channel_id}"
    try:
        resp = requests.get(feed_url, headers=REQUEST_HEADERS, timeout=10)
        resp.raise_for_status()
        root = ET.fromstring(resp.content)
    except (requests.RequestException, ET.ParseError):
        return fallback_name, []

    ns = {
        "atom": "http://www.w3.org/2005/Atom",
        "yt": "http://www.youtube.com/xml/schemas/2015",
        "media": "http://search.yahoo.com/mrss/",
    }
    title_el = root.find("atom:title", ns)
    channel_name = title_el.text.strip() if title_el is not None and title_el.text else fallback_name

    results = []
    for entry in root.findall("atom:entry", ns):
        vid_el = entry.find("yt:videoId", ns)
        if vid_el is None or not vid_el.text:
            continue
        video_id = vid_el.text.strip()
        pub_el = entry.find("atom:published", ns)
        pub_dt = parse_iso_datetime(pub_el.text if pub_el is not None else "")
        if pub_dt and pub_dt < cutoff_dt:
            continue
        if is_youtube_short(video_id):
            continue

        entry_title = entry.findtext("atom:title", default="", namespaces=ns).strip()
        desc_el = entry.find("media:group/media:description", ns)
        description = desc_el.text.strip() if desc_el is not None and desc_el.text else ""
        results.append({
            "video_id": video_id,
            "title": entry_title,
            "description": description,
            "channel": channel_name,
            "channel_handle": channel_handle,
            "published_at": pub_dt.isoformat() if pub_dt else "",
            "url": f"https://www.youtube.com/watch?v={video_id}",
            "source": "youtube_rss",
        })
        if len(results) >= max_per_channel:
            break

    return channel_name, results


def fetch_latest_videos(days=7, max_per_channel=3, channels_file=None, min_duration_seconds=None):
    """Fetch recent long-form videos across all channels in channels.txt."""
    channels = load_channels(channels_file)
    if not channels:
        print("⚠ channels.txt 为空或不存在。")
        return []

    cutoff_dt = datetime.now(timezone.utc) - timedelta(days=days)
    min_dur = get_min_duration_seconds(min_duration_seconds)
    use_api = is_api_key_configured()
    api_key = os.getenv("YOUTUBE_API_KEY", "").strip() if use_api else ""

    mode_label = "YouTube Data API v3（RSS 兜底）" if use_api else "YouTube 免费 RSS（未配置 API Key）"
    filter_label = (
        f"过滤 Shorts 与 <{min_dur // 60} 分钟短视频"
        if use_api and min_dur > 0
        else "过滤 Shorts"
    )
    print(f"抓取引擎：{mode_label}")
    print(f"筛选窗口：过去 {days} 天（每频道最多 {max_per_channel} 条长视频，{filter_label}）")
    print("=" * 60)

    all_videos = []
    for handle in channels:
        print(f"检查频道：{handle}")
        channel_name, videos = None, []
        if use_api and api_key:
            try:
                channel_name, videos = fetch_channel_videos_api(
                    api_key, handle, cutoff_dt, max_per_channel, min_dur
                )
            except Exception as exc:
                print(f"  ⚠ API 查询失败（{str(exc)[:100]}），降级到 RSS...")
                channel_name, videos = fetch_channel_videos_rss(
                    handle, cutoff_dt, max_per_channel
                )
        else:
            channel_name, videos = fetch_channel_videos_rss(
                handle, cutoff_dt, max_per_channel
            )

        if channel_name:
            print(f"  频道：{channel_name} → 命中 {len(videos)} 条")
            for v in videos:
                dur = v.get("duration_seconds")
                dur_tag = f", {dur // 60}min" if isinstance(dur, int) else ""
                print(f"    • {v['title'][:70]} ({v['published_at'][:10]}{dur_tag})")
            all_videos.extend(videos)
        else:
            print("  ✗ 未找到该频道或抓取失败")

    print("=" * 60)
    print(f"共发现 {len(all_videos)} 条候选长视频。")
    return all_videos


if __name__ == "__main__":
    fetch_latest_videos()
