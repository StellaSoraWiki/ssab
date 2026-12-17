# SPDX-License-Identifier: CC0-1.0

"""SMP step 2: hunt the Social Media Posts series' posts on Pacchi.

Pages the Pacchi search pages to exhaustion for the OPML feeds covering
Nova Manga, Nova Doodles and Misti's Investigation Journal in EN/JP/KR,
plus extra discovery searches for the two feed-less series (Trekker
Tidbits, Client Observation Report). Every query is verified: if it
returns nothing, recorded fallbacks are tried (the OPML's JP Odyssey
query was broken in exactly this way) and the correction is reported.
The searches come from the registry source definitions in
sources/posts.yaml, grouped by series label.

Usage: python3 smp_step2_hunt.py
Stores the search pool and query report in ssab.db.
"""

import time

from connectors.pacchi import (
    ACCOUNTS,
    fetch_search_page,
    next_page_url,
    parse_items,
    search_url,
)
from core import registry
from core.storage import load_json, save_json

from core.config import load_flags

_FLAGS = load_flags("sources/posts")


MAX_PAGES = _FLAGS["smp_search_pages"]


def _registry_searches():
    """Build the search map from the registry source definitions.

    Returns label -> {lang: [queries in try order]}; the first
    non-empty query wins. The definitions are the pacchi_search
    sources in sources/posts.yaml, grouped by their series label.
    """
    searches = {}
    for definition in registry.load_sources("posts").values():
        options = definition.get("options") or {}
        if options.get("store") != "search":
            continue
        label = options["series"]
        searches.setdefault(label, {})[definition["language"]] = list(
            options["queries"]
        )
    return searches


SEARCHES = _registry_searches()


def hunt_query(lang, query):
    account = ACCOUNTS[lang]
    url = search_url(account, query)
    seen, posts = set(), []
    for page_no in range(1, MAX_PAGES + 1):
        raw = fetch_search_page(url)
        items = parse_items(raw, account)
        new = [p for p in items if p["id"] not in seen]
        for p in new:
            seen.add(p["id"])
            posts.append(p)
        print(
            f"  {lang} q={query!r} page {page_no}: {len(items)} items, "
            f"{len(new)} new, total {len(posts)}",
            flush=True,
        )
        next_url = next_page_url(url, raw)
        if not next_url or not items:
            break
        url = next_url
        time.sleep(_FLAGS["page_spacing_seconds"])
    posts.sort(key=lambda p: p["timestamp_ms"])
    return posts


OUT_NAME = _FLAGS["smp_search_record"]


def main():
    out, report = {}, {}
    try:
        saved = load_json(OUT_NAME)
    except FileNotFoundError:
        pass
    else:
        out, report = saved["searches"], saved["query_report"]
        print(
            "resuming; already have:", {k: list(v) for k, v in out.items()}, flush=True
        )
    for label, per_lang in SEARCHES.items():
        out.setdefault(label, {})
        for lang, queries in per_lang.items():
            if out[label].get(lang):
                continue
            for query in queries:
                print(f"== {label} {lang}: trying {query!r}", flush=True)
                posts = hunt_query(lang, query)
                report[f"{label}/{lang}/{query}"] = len(posts)
                if posts:
                    out[label][lang] = posts
                    print(
                        f"   -> {len(posts)} posts "
                        f"({posts[0]['date_utc']} .. {posts[-1]['date_utc']})",
                        flush=True,
                    )
                    break
                print("   -> empty, trying fallback if any", flush=True)
            save_json(OUT_NAME, {"searches": out, "query_report": report})
    save_json(OUT_NAME, {"searches": out, "query_report": report})


if __name__ == "__main__":
    main()
