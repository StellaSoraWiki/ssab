# SPDX-License-Identifier: CC0-1.0

"""Fetch upload records from a YouTube channel RSS feed.

Each source names one channel by its channel ID in the account
field. The feed lists the channel's most recent uploads, newest
first, with no paging; classification and matching belong to the
pipeline. The endpoint field may override the feed URL for tests
or mirrors.
"""

import time
import xml.etree.ElementTree as ET

import requests

from core.config import load_flags
from core.http import UA

_FLAGS = load_flags("connectors/youtube")
_FEED_URL = "https://www.youtube.com/feeds/videos.xml"
_NAMESPACES = {
    "atom": "http://www.w3.org/2005/Atom",
    "yt": "http://www.youtube.com/xml/schemas/2015",
}


def parse_feed(xml_bytes, language):
    """Parse one channel feed into upload records, newest first.

    Each record carries the video ID as post_id, the source
    language, the title, the published timestamp, the link form
    ("watch" or "shorts"), and the link itself. An entry missing
    any of those fields raises RuntimeError rather than emitting a
    partial record.
    """
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError as exc:
        raise RuntimeError(f"unparsable YouTube feed: {exc}") from exc
    records = []
    for entry in root.findall("atom:entry", _NAMESPACES):
        video_id = entry.findtext("yt:videoId", namespaces=_NAMESPACES)
        title = entry.findtext("atom:title", namespaces=_NAMESPACES)
        published = entry.findtext(
            "atom:published", namespaces=_NAMESPACES
        )
        link = entry.find("atom:link", _NAMESPACES)
        url = link.get("href") if link is not None else None
        if not video_id or not title or not published or not url:
            raise RuntimeError("YouTube feed entry missing a field")
        records.append(
            {
                "post_id": video_id,
                "language": language,
                "title": title,
                "published": published,
                "form": "shorts" if "/shorts/" in url else "watch",
                "url": url,
            }
        )
    return records


def window_overrun(state, records_all):
    """Return True when the feed window skipped unseen uploads.

    The feed holds only the most recent uploads, so a poll gap can
    push unseen uploads out of the window. That shows as a feed
    whose entries are all unknown and whose oldest entry is newer
    than the newest upload the state watermark last saw.
    """
    watermark = state.get("watermark") or {}
    newest_seen = watermark.get("newest_published")
    if not newest_seen or not records_all:
        return False
    seen = set(state.get("seen_ids", []))
    if any(record["post_id"] in seen for record in records_all):
        return False
    oldest = min(record["published"] for record in records_all)
    return oldest > newest_seen


def _feed_url(source):
    """Return the feed URL for one source definition."""
    base = source.get("endpoint") or _FEED_URL
    separator = "&" if "?" in base else "?"
    return f"{base}{separator}channel_id={source.get('account', '')}"


def _fetch_feed(source):
    """Fetch the raw feed document, retrying with exponential backoff.

    The wait doubles from backoff_start_seconds up to
    backoff_cap_seconds between attempts, so a transient failure
    or rate limit is ridden out instead of failing the poll.
    """
    url = _feed_url(source)
    headers = {"User-Agent": UA or "ssab/1.0"}
    error = None
    for attempt in range(_FLAGS["transport_attempts"]):
        try:
            response = requests.get(
                url, headers=headers, timeout=_FLAGS["timeout_seconds"]
            )
            response.raise_for_status()
            return response.content
        except requests.RequestException as exc:
            error = exc
            if attempt + 1 < _FLAGS["transport_attempts"]:
                wait = min(
                    _FLAGS["backoff_cap_seconds"],
                    _FLAGS["backoff_start_seconds"] * 2**attempt,
                )
                time.sleep(wait)
    raise RuntimeError(f"failed to fetch {url}: {error}")


def _watermark(records_all, state):
    """Return the watermark for a feed, keeping the prior one if empty."""
    if not records_all:
        return state.get("watermark")
    newest = max(records_all, key=lambda record: record["published"])
    return {
        "newest_id": newest["post_id"],
        "newest_published": newest["published"],
        "oldest_published": min(
            record["published"] for record in records_all
        ),
    }


def poll(source_key, source, state, *, backfill=False, pause_seconds=0.0,
         page_size=100, max_pages=None, on_record=None):
    """Poll one source and return (records, next_state).

    Records the state already knows are skipped. When on_record is
    given it is called with each new record, and the returned
    record list stays empty. State carries the known video IDs
    under "seen_ids", a feed watermark, and whether this poll
    overran the feed window. The feed has no paging, so backfill
    and incremental polls read the same window and differ only in
    what the state already knows.
    """
    records_all = parse_feed(
        _fetch_feed(source), source.get("language", "")
    )
    overrun = window_overrun(state, records_all)
    records = []
    known = set(state.get("seen_ids", []))
    for record in records_all:
        if record["post_id"] in known:
            continue
        if on_record is not None:
            on_record(record)
        else:
            records.append(record)
        known.add(record["post_id"])
        if pause_seconds:
            time.sleep(pause_seconds)
    next_state = {
        "seen_ids": sorted(known),
        "watermark": _watermark(records_all, state),
        "window_overrun": overrun,
    }
    return records, next_state
