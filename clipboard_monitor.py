"""
clipboard_monitor.py - Downloadable URL classification shared with the Qt clipboard listener.
"""
from __future__ import annotations

from pathlib import Path
from typing import List
import urllib.parse

from utils import is_valid_url



def is_downloadable_url(text: str, monitored_extensions: List[str]) -> bool:
    """Check if clipboard content looks like an actionable download URL (Tk monitor and the Qt window share it)."""
    cleaned = text.strip()
    if not is_valid_url(cleaned):
        return False

    parsed = urllib.parse.urlparse(cleaned)
    path = parsed.path.lower()
    suffix = Path(path).suffix.lstrip(".")

    # If extension matches monitored list
    if suffix and suffix in monitored_extensions:
        return True

    # Video platforms always trigger
    video_domains = [
        "youtube.com", "youtu.be", "vimeo.com", "dailymotion.com",
        "tiktok.com", "instagram.com", "twitter.com", "x.com"
    ]
    if any(vd in parsed.netloc.lower() for vd in video_domains):
        return True

    # Common download keywords in URL or query
    download_keywords = ["download", "dl", "getfile", "attachment", "archive"]
    if any(kw in cleaned.lower() for kw in download_keywords):
        return True

    return False
