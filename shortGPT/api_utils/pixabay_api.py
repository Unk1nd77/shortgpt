"""Stock video search on Pixabay (replaces Pexels, which stopped issuing API keys in 2026).

Docs: https://pixabay.com/api/docs/ — 100 requests / 60 s per key; search responses must be cached for 24 h.
Pixabay has no orientation filter for videos, so we pick by width/height and crop to vertical afterwards.
"""
import hashlib
import json
import time
from pathlib import Path

import requests

from shortGPT.config.api_db import ApiKeyManager

SEARCH_URL = "https://pixabay.com/api/videos/"
CACHE_DIR = Path(".cache/pixabay")
CACHE_TTL_S = 24 * 3600
TARGET_DURATION_S = 15


def search_videos(query_string):
    """Raw Pixabay hits for a query, from a 24-hour disk cache when possible. Any error -> []."""
    cache_file = CACHE_DIR / (hashlib.sha256(query_string.lower().encode()).hexdigest()[:24] + ".json")
    if cache_file.exists() and time.time() - cache_file.stat().st_mtime < CACHE_TTL_S:
        return json.loads(cache_file.read_text(encoding="utf-8"))
    params = {"key": ApiKeyManager.get_api_key("PIXABAY_API_KEY"), "q": query_string[:100],
              "per_page": 50, "safesearch": "true"}
    try:
        response = requests.get(SEARCH_URL, params=params, timeout=20)
        response.raise_for_status()
        hits = response.json().get("hits", [])
    except (requests.RequestException, ValueError) as e:
        # Do not print the exception text: it can contain the request URL with the key.
        print(f"Pixabay search failed for {query_string!r}: {type(e).__name__}")
        return []
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    cache_file.write_text(json.dumps(hits), encoding="utf-8")
    return hits


def _rank(version, orientation_landscape):
    """Lower is better. Prefer the target orientation at full size, then sources big enough to crop."""
    w, h = version["width"], version["height"]
    if orientation_landscape:
        return 0 if (w >= 1920 and h >= 1080 and w > h) else 2
    if h > w and h >= 1920:
        return 0                     # vertical, full size
    if h >= 2160:
        return 1                     # 4K horizontal: centre crop to 9:16 keeps 1215x2160
    if h >= 1080:
        return 2                     # crop then upscale: softer, still usable
    return 9


def getBestVideo(query_string, orientation_landscape=True, used_vids=[]):
    """URL of the best unused clip for the query, or None. Same contract as the old Pexels helper."""
    candidates = []
    for hit in search_videos(query_string):
        if str(hit.get("id")) in used_vids:
            continue
        versions = [v for v in (hit.get("videos") or {}).values() if v and v.get("url") and v.get("width")]
        if not versions:
            continue
        best = min(versions, key=lambda v: (_rank(v, orientation_landscape), v["width"] * v["height"]))
        rank = _rank(best, orientation_landscape)
        if rank < 9:
            candidates.append((rank, abs(TARGET_DURATION_S - int(hit.get("duration") or 0)), best["url"], str(hit["id"])))
    if not candidates:
        print("NO LINKS found for this round of search with query :", query_string)
        return None
    _rank_, _dur, url, vid = min(candidates)
    used_vids.append(vid)
    return url
