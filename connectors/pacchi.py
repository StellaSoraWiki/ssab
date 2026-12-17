# SPDX-License-Identifier: CC0-1.0

"""Fetch and parse Pacchi search, timeline, and post pages."""

import html as html_mod
import os
import re
import time
import urllib.parse
from datetime import datetime, timezone

from core import http
from core.config import load_flags
from core.http import curl_with_status as _curl_once

_FLAGS = load_flags("sources/posts")
_PACCHI = load_flags("connectors/pacchi")
PACCHI = os.getenv(_PACCHI["base_env"], "").rstrip("/")
ACCOUNTS = {
    language: os.getenv(
        _PACCHI["account_env_template"].format(language=language), ""
    )
    for language in _FLAGS["languages"]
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
    # With no Pacchi base configured, posts live at their public URL
    base = (
        os.getenv(_PACCHI["post_base_env"])
        or PACCHI
        or _PACCHI["post_base_fallback"]
    )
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
    scan_chars=None,
):
    """Fetch one post (text, images, videos) from its Pacchi post page,
    retrying until the main tweet's attachments show up."""
    if scan_chars is None:
        scan_chars = _PACCHI["direct_scan_chars"]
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


# ------------------------------------------------------------- polling
# The first PacchiError of a run latches: every later fetch returns
# an empty page, so one outage is reported once and the remaining
# polls in the run stop at their first page
_OUTAGE = [False]
_OUTAGE_ERROR = [None]


def _latched_fetch(fetch_fn, url):
    """One page fetch through the outage latch."""
    if _OUTAGE[0]:
        return ""
    try:
        return fetch_fn(url)
    except PacchiError as ex:
        _OUTAGE[0] = True
        _OUTAGE_ERROR[0] = ex
        return ""


def _claim_outage():
    """Return the latched outage error once, clearing it."""
    error = _OUTAGE_ERROR[0]
    _OUTAGE_ERROR[0] = None
    return error


def _emit(post, on_record, records):
    record = {**post, "post_id": post["id"]}
    if on_record is not None:
        on_record(record)
    else:
        records.append(record)


def _hunt_search(account, query, known):
    """One incremental search: page newest-first and stop after the
    first page whose items are all already known (that page is the
    one-page overlap buffer and is still returned). The pools are
    fully backfilled, so anything older is already stored; this
    never pages to exhaustion. Returns (posts, pages_fetched) with
    posts sorted oldest first."""
    url = search_url(account, query)
    seen, posts = set(), []
    pages = 0
    for _page_no in range(1, _FLAGS["search_pages"] + 1):
        raw = _latched_fetch(fetch_search_page, url)
        pages += 1
        items = parse_items(raw, account)
        fresh = [p for p in items if p["id"] not in known]
        for p in items:
            if p["id"] not in seen:
                seen.add(p["id"])
                posts.append(p)
        if not items or not fresh:
            break
        next_url = next_page_url(url, raw)
        if not next_url:
            break
        url = next_url
        time.sleep(_FLAGS["page_spacing_seconds"])
    posts.sort(key=lambda p: p["timestamp_ms"])
    return posts, pages


def _poll_search(source, state, on_record):
    account = source["account"]
    language = source["language"]
    if not PACCHI or not account:
        raise RuntimeError(
            f"Set PACCHI_BASE and X_ACCOUNT_{language} for this search"
        )
    options = source.get("options") or {}
    queries = options.get("queries") or [source["query"]]
    known = set(state.get("seen_ids", []))
    seen = set(known)
    records = []
    pages_total = 0
    query_counts = {}
    for query in queries:
        posts, pages = _hunt_search(account, query, known)
        pages_total += pages
        query_counts[query] = len(posts)
        for post in posts:
            _emit(post, on_record, records)
            seen.add(post["id"])
        if posts:
            break
    next_state = {
        "seen_ids": sorted(seen),
        "pages": pages_total,
        "query_counts": query_counts,
    }
    error = _claim_outage()
    if error is not None:
        next_state["errors"] = [
            [
                "pacchi_unavailable",
                "search: skipping Pacchi fetches for the rest of "
                f"this run ({error})",
            ]
        ]
    return records, next_state


def _poll_timeline(source, state, on_record):
    account = source["account"]
    language = source["language"]
    if not PACCHI or not account:
        raise RuntimeError(
            f"Set PACCHI_BASE and X_ACCOUNT_{language} for this timeline"
        )
    known = set(state.get("seen_ids", []))
    seen = set(known)
    records = []
    pages = 0
    url = f"{PACCHI}/{account}"
    for _page_no in range(1, _FLAGS["timeline_pages"] + 1):
        raw = _latched_fetch(fetch_timeline_page, url)
        pages += 1
        items = parse_items(raw, account)
        fresh = [p for p in items if p["id"] not in known]
        for post in fresh:
            _emit(post, on_record, records)
            seen.add(post["id"])
        if not items or not fresh:
            break
        next_url = next_page_url(url, raw)
        if not next_url:
            break
        url = next_url
        time.sleep(_FLAGS["page_spacing_seconds"])
    next_state = {"seen_ids": sorted(seen), "pages": pages}
    error = _claim_outage()
    if error is not None:
        next_state["errors"] = [
            [
                "pacchi_unavailable",
                "timeline: skipping Pacchi fetches for the rest of "
                f"this run ({error})",
            ]
        ]
    return records, next_state


def poll(source_key, source, state, *, backfill=False, pause_seconds=0.0,
         page_size=100, max_pages=None, on_record=None):
    """Poll one Pacchi source and return (records, next_state).

    Polls are incremental only: searches page newest first and stop
    at known posts, and the source's queries are tried in order
    until one returns posts. Timelines emit only posts the state
    does not know. The pools are backfilled by the posts backfill
    steps, so backfill is accepted and ignored. Emitted records are
    the parsed post dictionaries plus a "post_id" entry naming the
    post ID. A poll that hits the run's Pacchi outage reports it
    once in its next state under "errors".

    When the connector's poll_enabled flag is off, a poll is a
    no-op that returns no records and keeps the state's known IDs,
    so callers never fail on missing Pacchi configuration.
    """
    if not _PACCHI["poll_enabled"]:
        return [], {"seen_ids": sorted(set(state.get("seen_ids", [])))}
    if source["kind"] == "pacchi_timeline":
        return _poll_timeline(source, state, on_record)
    return _poll_search(source, state, on_record)
