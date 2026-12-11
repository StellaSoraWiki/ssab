# SPDX-License-Identifier: CC0-1.0

"""SMP step 2b: page the three accounts' full timelines on pacchi.

Trekker Tidbits and Client Observation Report have no OPML search feed,
so their JP/KR counterparts (and the EN posts for the table's link-less
rows) are matched from the accounts' profile timelines. Pages each
profile backwards until the oldest item on a page predates CUTOFF
(before the earliest table post), collecting every post:
id, snowflake timestamp, text, image and video URLs.

Usage: python3 smp_step2b_timeline.py [EN|JP|KR ...]  (default: all)
Checkpoints each account timeline and paging URL in ssab.db after every page.
"""

import sys
import time

from connectors.pacchi import (
    ACCOUNTS,
    PACCHI,
    fetch_timeline_page,
    next_page_url,
    parse_items,
)
from core.storage import load_records, save_records

from core.config import load_flags
from pipelines.posts.smp.smp_step2c_windows import load_backfill_windows

_FLAGS = load_flags("sources/posts")

CUTOFF_MS = load_backfill_windows()["timeline_cutoff_ms"]
MAX_PAGES = _FLAGS["smp_timeline_pages"]


def hunt_timeline(lang):
    account = ACCOUNTS[lang]
    name = f"smp_posts_timeline_{lang}.json"
    cursor_name = name + ".cursor"
    checkpoint = load_records(name, cursor_name)
    posts = checkpoint.get(name, [])
    seen = {p["id"] for p in posts}
    url = checkpoint.get(cursor_name) or f"{PACCHI}/{account}"
    if name in checkpoint:
        print(f"{lang}: resuming with {len(posts)} posts", flush=True)
    for page_no in range(1, MAX_PAGES + 1):
        raw = fetch_timeline_page(url)
        items = parse_items(raw, account)
        new = [p for p in items if p["id"] not in seen]
        for p in new:
            seen.add(p["id"])
            posts.append(p)
        posts.sort(key=lambda p: p["timestamp_ms"])
        oldest = posts[0]["date_utc"] if posts else "-"
        print(
            f"{lang} page {page_no}: {len(items)} items, {len(new)} new, "
            f"total {len(posts)}, oldest so far {oldest}",
            flush=True,
        )
        next_url = next_page_url(url, raw) if items else None
        save_records({name: posts, cursor_name: next_url or url})
        if not next_url:
            print(f"{lang}: no more pages", flush=True)
            break
        url = next_url
        if items and min(p["timestamp_ms"] for p in items) < CUTOFF_MS:
            print(f"{lang}: reached cutoff", flush=True)
            break
        time.sleep(_FLAGS["page_spacing_seconds"])
    return posts


def main():
    langs = sys.argv[1:] or ["EN", "JP", "KR"]
    for lang in langs:
        posts = hunt_timeline(lang)
        print(
            f"{lang}: {len(posts)} posts total, "
            f"{posts[0]['date_utc'] if posts else '-'} .. "
            f"{posts[-1]['date_utc'] if posts else '-'}",
            flush=True,
        )


if __name__ == "__main__":
    main()
