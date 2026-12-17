# SPDX-License-Identifier: CC0-1.0

"""Poll an official news site that exposes the shared JSON API.

Every site serves the same endpoints under its own base URL: a type
list, a paged post list per type, and a post detail document. Sites
differ in how the detail document is addressed and in what each type
value means, so the adapter reads the site's own type list and maps
each label to a canonical category.
"""

import time

import requests

from core.config import load_flags
from core.http import browser_ua

_FLAGS = load_flags("connectors/official_news")
_LABEL_CATEGORIES = _FLAGS["label_categories"]
_ATTEMPTS = _FLAGS["attempts"]
_ERROR_WAITS = _FLAGS["error_waits_seconds"]
_RATE_LIMIT_WAITS = _FLAGS["rate_limit_waits_seconds"]


def _get_json(session, url, params=None):
    """GET one API document, retrying transient failures.

    Rate limiting is retried on a longer backoff than other errors,
    so a throttled poll slows down instead of failing.
    """
    error = None
    failures = 0
    waits = 0
    while True:
        try:
            response = session.get(
                url, params=params, timeout=_FLAGS["timeout_seconds"]
            )
            if response.status_code == 429:
                if waits >= len(_RATE_LIMIT_WAITS):
                    raise RuntimeError(f"rate limited fetching {url}")
                time.sleep(_RATE_LIMIT_WAITS[waits])
                waits += 1
                continue
            response.raise_for_status()
            data = response.json()
            if data.get("code") != 0:
                raise ValueError(f"API error for {url}: {data.get('message')}")
            return data["data"]
        except (requests.RequestException, ValueError) as exc:
            error = exc
            failures += 1
            if failures >= _ATTEMPTS:
                raise RuntimeError(f"failed to fetch {url}: {error}") from exc
            time.sleep(_ERROR_WAITS[failures - 1])


def _list_page(session, base, type_value, index, size):
    return _get_json(
        session,
        f"{base}{_FLAGS['news_list_path']}",
        params={"index": index, "size": size, "type": type_value},
    )


def _detail_url(base, style, post_id):
    if style == "path":
        template = _FLAGS["news_detail_path_template"]
        return base + template.format(post_id=post_id)
    return base + _FLAGS["news_detail_query_path"]


def poll(source_key, source, state, *, backfill=False, pause_seconds=0.0,
         page_size=100, max_pages=None, on_record=None):
    """Poll one news source and return (records, next_state).

    A backfill lists every post the site offers; an incremental poll
    pages newest first and stops at posts the state already knows.
    Detail documents are fetched only for posts the state does not
    know, so an interrupted backfill resumes where it stopped. When
    on_record is given it is called with each fetched record, and the
    returned record list stays empty.
    State carries the set of known post IDs under "seen_ids".
    """
    base = source["endpoint"].rstrip("/")
    options = source.get("options") or {}
    style = options.get("detail_style", "query")
    page_size = options.get("page_size", page_size)
    seen = set(state.get("seen_ids", []))
    session = requests.Session()
    session.headers.update({"User-Agent": browser_ua()})

    types = _get_json(session, base + _FLAGS["news_type_path"])
    categories = {
        entry["value"]: _LABEL_CATEGORIES.get(entry["label"], entry["value"])
        for entry in types
    }

    rows_by_id = {}
    for type_value in categories:
        index = 1
        while True:
            page = _list_page(session, base, type_value, index, page_size)
            rows = page.get("rows") or []
            for row in rows:
                rows_by_id.setdefault(row["id"], row)
            if backfill:
                # A type is exhausted when its pages run out
                if not rows or index * page_size >= page.get("count", 0):
                    break
            else:
                if not rows or all(row["id"] in seen for row in rows):
                    break
                if max_pages is not None and index >= max_pages:
                    break
            index += 1

    records = []
    known = set(seen)
    for post_id in sorted(rows_by_id):
        if post_id in seen:
            continue
        if style == "path":
            data = _get_json(session, _detail_url(base, style, post_id))
        else:
            data = _get_json(
                session, _detail_url(base, style, post_id),
                params={"id": post_id},
            )
        news = data["news"]
        record = {
            "source": source_key,
            "language": source.get("language", ""),
            "post_id": news["id"],
            "title": news["title"],
            "type": news["type"],
            "type_label": news.get("typeLabel", ""),
            "category": categories.get(news["type"], news["type"]),
            "publish_ms": news["publishTime"],
            "link": base + _FLAGS["post_link_path_template"].format(
                post_id=news["id"]
            ),
            "thumbnail": news.get("thumbnail", ""),
            "content_html": news.get("content", ""),
        }
        if on_record is not None:
            on_record(record)
        else:
            records.append(record)
        known.add(post_id)
        if pause_seconds:
            time.sleep(pause_seconds)
    return records, {"seen_ids": sorted(known)}
