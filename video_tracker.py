"""
Video Tracker: Keeps track of processed YouTube video IDs to avoid duplicates.
Uses UTF-8 JSON so Chinese and Unicode titles serialize cleanly.
"""

import json
import os
from datetime import datetime, timezone

TRACKER_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "processed_videos.json")


def load_processed_videos(tracker_file=None):
    """Load the processed videos dictionary from disk."""
    path = tracker_file or TRACKER_FILE
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
            if isinstance(data, dict) and "videos" in data:
                return data
    return {"videos": {}}


def save_processed_videos(data, tracker_file=None):
    """Save the processed videos dictionary to disk."""
    path = tracker_file or TRACKER_FILE
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")


def is_video_processed(video_id, tracker_file=None):
    """Check whether a video ID has already been processed."""
    data = load_processed_videos(tracker_file)
    return video_id in data["videos"]


def filter_new_videos(videos, tracker_file=None):
    """Return only videos whose video_id has not yet been processed."""
    processed = load_processed_videos(tracker_file)["videos"]
    new_videos = []

    for video in videos:
        vid = video["video_id"]
        if vid in processed:
            print(f"  ⏭ 跳过（已处理）: {video['title'][:55]}")
        else:
            new_videos.append(video)

    return new_videos


def mark_videos_processed(videos, tracker_file=None):
    """Mark a batch of videos as processed after a successful EPUB build."""
    if not videos:
        return
    data = load_processed_videos(tracker_file)
    now_iso = datetime.now(timezone.utc).isoformat()
    for video in videos:
        data["videos"][video["video_id"]] = {
            "title": video.get("title", ""),
            "channel": video.get("channel", ""),
            "published_at": video.get("published_at", ""),
            "processed_at": now_iso,
        }
    save_processed_videos(data, tracker_file)


def get_processed_count(tracker_file=None):
    """Return the total number of tracked processed videos."""
    return len(load_processed_videos(tracker_file)["videos"])


if __name__ == "__main__":
    data = load_processed_videos()
    print(f"Total processed videos: {len(data['videos'])}\n")
    for video_id, info in data["videos"].items():
        print(f"• {info.get('channel', '')}: {info.get('title', '')[:60]} ({video_id})")
        print(f"  Processed: {info.get('processed_at', '')}\n")
