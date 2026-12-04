"""Fetch and parse Pacchi search, timeline, and post pages."""

import html as html_mod
import os
import re
import time
import urllib.parse
from datetime import datetime, timezone

from shared import http
from shared.config import load_flags
from shared.http import curl_with_status as _curl_once

_FLAGS = load_flags("sources/posts")
_PACCHI = load_flags("connectors/pacchi")
PACCHI = os.getenv("PACCHI_BASE", "").rstrip("/")
ACCOUNTS = {
    language: os.getenv(f"X_ACCOUNT_{language}", "") for language in _FLAGS["languages"]
}


class PacchiError(RuntimeError):
    """Pacchi is unavailable to the HTTP client."""


def curl_pacchi(url):
    """GET a Pacchi URL with capped exponential backoff (budget above).
    Returns the body bytes on any non-retryable response; raises
    PacchiError for a browser challenge or when the budget is exhausted."""
    backoff = _PACCHI["pacchi_backoff_seconds"]
    retries = len(backoff)
    last = "no attempt made"
    for attempt in range(retries + 1):
        rc, body, status = _curl_once(url)
        if rc == 0 and b'id="anubis_challenge"' in body:
            raise PacchiError(
                f"Anubis browser challenge at {url}; "
                "use a feed that allows automated requests"
            )
        if rc == 0 and body and status is not None and status != 429 and status < 500:
            return body
        last = f"rc={rc} http={status} bytes={len(body)}"
        if attempt == retries:
            break
        wait = backoff[attempt]
        print(
            f"  Pacchi fetch failed ({last}); backoff {wait}s, "
            f"retry {attempt + 1}/{retries}: {url[:80]}",
            flush=True,
        )
        time.sleep(wait)
    raise PacchiError(
        f"Pacchi fetch failed after " f"{retries} retries ({last}): {url}"
    )


def snowflake_ms(post_id):
    """Convert a post identifier to epoch milliseconds."""
    return (int(post_id) >> 22) + 1288834974657


def snowflake_iso(post_id):
    return datetime.fromtimestamp(
        snowflake_ms(post_id) / 1000, tz=timezone.utc
    ).strftime("%Y-%m-%dT%H:%M:%SZ")


def post_url(account, post_id):
    base = os.getenv("PACCHI_POST_BASE") or PACCHI
    return f"{base.rstrip('/')}/{account}/status/{post_id}"


def curl_bytes(url):
    """Fetch a Pacchi URL with its service-specific retry policy."""
    if PACCHI and url.startswith(PACCHI + "/"):
        return curl_pacchi(url)
    return http.curl_bytes(url)


def content_to_text(inner):
    inner = re.sub(r'<img[^>]*alt="([^"]*)"[^>]*>', r"\1", inner)
    inner = re.sub(r"<br\s*/?>", "\n", inner)
    inner = re.sub(r"<[^>]+>", "", inner)
    text = html_mod.unescape(inner)
    return "\n".join(line.rstrip() for line in text.split("\n")).strip()


def parse_items(page_html, account):
    posts = []
    chunks = page_html.split('<div class="timeline-item')[1:]
    for chunk in chunks:
        m = re.search(r'href="/' + account + r'/status/(\d+)#m"', chunk)
        if not m:
            continue
        pid = m.group(1)
        cm = re.search(
            r'<div class="tweet-content[^"]*" dir="auto">(.*?)</div>', chunk, re.S
        )
        images = [
            html_mod.unescape(u)
            for u in re.findall(r'<a class="still-image" href="([^"]+)"', chunk)
        ]
        videos = [
            html_mod.unescape(u) for u in re.findall(r'<source src="([^"]+)"', chunk)
        ]
        posts.append(
            {
                "account": account,
                "id": pid,
                "timestamp_ms": snowflake_ms(pid),
                "date_utc": snowflake_iso(pid),
                "text": content_to_text(cm.group(1)) if cm else "",
                "images": images,
                "videos": videos,
                "url": post_url(account, pid),
            }
        )
    return posts


def search_url(account, query):
    params = urllib.parse.urlencode({"f": "tweets", "q": query})
    return f"{PACCHI}/{account}/search?{params}"


def next_page_url(url, page_html):
    match = re.search(r'<div class="show-more"><a href="([^"]+)">', page_html)
    if match:
        return urllib.parse.urljoin(url, html_mod.unescape(match.group(1)))
    return None


def linked_id(row, lang):
    url = row["links"].get(lang)
    m = re.search(r"status/(\d+)", url) if url else None
    return m.group(1) if m else None


def fetch_post_direct(
    account,
    pid,
    *,
    images_only=False,
    attempts=_PACCHI["direct_attempts"],
    scan_chars=6000,
):
    """Fetch one post (text, images, videos) from its Pacchi post page,
    retrying until the main tweet's attachments show up."""
    text, images, videos = "", [], []
    for _ in range(attempts):
        raw = curl_bytes(f"{PACCHI}/{account}/status/{pid}").decode("utf-8", "replace")
        start = raw.find("main-tweet")
        seg = raw[start:] if start >= 0 else raw
        cm = re.search(
            r'<div class="tweet-content[^"]*" dir="auto">(.*?)</div>', seg, re.S
        )
        text = content_to_text(cm.group(1)) if cm else ""
        att = seg.find('<div class="attachments">')
        if att >= 0:
            stats = seg.find("tweet-stats", att)
            block = seg[att : stats if stats > att else att + scan_chars]
            images = [
                html_mod.unescape(u)
                for u in re.findall(r'<a class="still-image" href="([^"]+)"', block)
            ]
            if not images_only:
                videos = [
                    html_mod.unescape(u)
                    for u in re.findall(r'<source src="([^"]+)"', block)
                ]
        if images or videos:
            break
        time.sleep(_PACCHI["direct_retry_seconds"])
    return {
        "account": account,
        "id": pid,
        "timestamp_ms": snowflake_ms(pid),
        "date_utc": snowflake_iso(pid),
        "text": text,
        "images": images,
        "videos": videos,
        "url": post_url(account, pid),
        "source": "direct",
    }


def _fetch_page(url, *, search):
    raw = ""
    for i in range(_PACCHI["page_fetch_attempts"]):
        try:
            raw = curl_bytes(url).decode("utf-8", "replace")
        except PacchiError:
            raise
        except RuntimeError as ex:
            print(f"  curl failed ({ex}); retry {i + 1}", flush=True)
            time.sleep(_PACCHI["page_transport_backoff_seconds"] * (i + 1))
            continue
        if "timeline-item" in raw or (search and "show-more" in raw):
            return raw
        print(f"  empty page, retry {i + 1}: {url[:80]}", flush=True)
        time.sleep(_PACCHI["page_empty_backoff_seconds"] * (i + 1))
    return raw


def fetch_search_page(url):
    """Fetch a search page, propagating Pacchi outages."""
    return _fetch_page(url, search=True)


def fetch_timeline_page(url):
    """Fetch a timeline page, propagating Pacchi outages."""
    return _fetch_page(url, search=False)


def fetch_window_page(url):
    """Light fetch: 3 attempts, modest backoff; '' on failure."""
    raw = ""
    for i in range(_PACCHI["window_fetch_attempts"]):
        try:
            raw = curl_bytes(url).decode("utf-8", "replace")
        except RuntimeError:
            time.sleep(_PACCHI["window_transport_backoff_seconds"] * (i + 1))
            continue
        if "timeline-item" in raw or "show-more" in raw:
            return raw
        time.sleep(_PACCHI["window_empty_backoff_seconds"] * (i + 1))
    return raw
