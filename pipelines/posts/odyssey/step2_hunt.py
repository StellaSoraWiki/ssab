# SPDX-License-Identifier: CC0-1.0

"""Step 2: hunt the Stella Odyssey posts on Pacchi.

Pages the Pacchi search pages (HTML) to exhaustion for the three Odyssey
feeds from sources/Stella_Sora_Hotlinks.opml -- EN search "Stella Odyssey",
JP search "ステラぱれーど" (see NOTE in QUERIES: the OPML's ステラぱれぼだ
matches nothing), KR search "스텔라 퍼레이드" -- following the
show-more cursor. Does NOT rely on the 20-item RSS. Collects every post:
account, post ID, snowflake-decoded timestamp, text, image URLs
(pbs.twimg.com, ?name=orig). Read-only.

Usage: python3 step2_hunt.py
Writes data/odyssey_posts.json (one list per language).
"""

import time

from connectors.pacchi import (
    ACCOUNTS,
    curl_bytes,
    next_page_url,
    parse_items,
    search_url,
)
from core.storage import save_json

# NOTE: the OPML's JP query is ステラぱれぼだ, but the JP posts actually use
# ステラぱれーど！ (long-vowel mark) -- the OPML query matches nothing.
# Hunt JP with the posts' real series name; flagged in the run report
from core.config import load_flags

_FLAGS = load_flags("sources/posts")
_PACCHI = load_flags("connectors/pacchi")

QUERIES = _FLAGS["odyssey_queries"]
MAX_PAGES = _FLAGS["odyssey_max_pages"]


def fetch_page(url):
    """Fetch one search page. Pacchi intermittently answers a valid search
    with an empty 'No items found' timeline; retry those with backoff.
    PacchiError (curl_bytes' capped exponential-backoff budget
    exhausted) propagates: the caller records it and moves on."""
    for i in range(_PACCHI["empty_page_attempts"]):
        raw = curl_bytes(url).decode("utf-8", "replace")
        if "timeline-item" in raw or "show-more" in raw:
            return raw
        print(f"  empty page, retry {i + 1}: {url[:80]}", flush=True)
        time.sleep(_PACCHI["empty_page_backoff_seconds"] * (i + 1))
    return raw


def hunt(lang):
    account = ACCOUNTS[lang]
    url = search_url(account, QUERIES[lang])
    seen, posts = set(), []
    for page_no in range(1, MAX_PAGES + 1):
        raw = fetch_page(url)
        items = parse_items(raw, account)
        new = [p for p in items if p["id"] not in seen]
        for p in new:
            seen.add(p["id"])
            posts.append(p)
        print(
            f"{lang} page {page_no}: {len(items)} items, {len(new)} new, "
            f"total {len(posts)}",
            flush=True,
        )
        next_url = next_page_url(url, raw)
        if not next_url or not items:
            break
        # Show-more hrefs are query-only relative URLs ("?f=tweets&..."):
        # resolve against the current page URL, not the host root
        url = next_url
        time.sleep(_FLAGS["page_spacing_seconds"])
    posts.sort(key=lambda p: p["timestamp_ms"])
    return posts


def main():
    out = {}
    for lang in ("EN", "JP", "KR"):
        out[lang] = hunt(lang)
        print(
            f"{lang}: {len(out[lang])} posts, "
            f"{out[lang][0]['date_utc'] if out[lang] else '-'} .. "
            f"{out[lang][-1]['date_utc'] if out[lang] else '-'}",
            flush=True,
        )
    save_json("odyssey_posts.json", out)


if __name__ == "__main__":
    main()
