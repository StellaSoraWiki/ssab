"""SMP step 2b: page the three accounts' full timelines on pacchi.

Trekker Tidbits and Client Observation Report have no OPML search feed,
so their JP/KR counterparts (and the EN posts for the table's link-less
rows) are matched from the accounts' profile timelines. Pages each
profile backwards until the oldest item on a page predates CUTOFF
(before the earliest table post), collecting every post:
id, snowflake timestamp, text, image and video URLs.

Usage: python3 smp_step2b_timeline.py [EN|JP|KR ...]  (default: all)
Writes data/smp_posts_timeline_<LANG>.json per account (checkpointed
after every page, safe to re-run / resume).
"""
import os
import sys
import time

from shared.pacchi import (
    ACCOUNTS,
    PACCHI,
    fetch_timeline_page,
    next_page_url,
    parse_items,
)
from shared.storage import DATA

from shared.config import load_flags

_FLAGS = load_flags('posts')

CUTOFF_MS = _FLAGS['smp_timeline_cutoff_ms']
MAX_PAGES = _FLAGS['smp_timeline_pages']


def hunt_timeline(lang):
    import json
    account = ACCOUNTS[lang]
    out_path = os.path.join(DATA, f'smp_posts_timeline_{lang}.json')
    posts, seen = [], set()
    url = f'{PACCHI}/{account}'
    if os.path.exists(out_path):
        with open(out_path, encoding='utf-8') as fh:
            posts = json.load(fh)
        seen = {p['id'] for p in posts}
        print(f'{lang}: resuming with {len(posts)} posts', flush=True)
        # resume from the saved cursor if present
        cursor_path = out_path + '.cursor'
        if os.path.exists(cursor_path):
            with open(cursor_path) as fh:
                url = fh.read().strip() or url
    for page_no in range(1, MAX_PAGES + 1):
        raw = fetch_timeline_page(url)
        items = parse_items(raw, account)
        new = [p for p in items if p['id'] not in seen]
        for p in new:
            seen.add(p['id'])
            posts.append(p)
        posts.sort(key=lambda p: p['timestamp_ms'])
        oldest = posts[0]['date_utc'] if posts else '-'
        print(f'{lang} page {page_no}: {len(items)} items, {len(new)} new, '
              f'total {len(posts)}, oldest so far {oldest}', flush=True)
        with open(out_path, 'w', encoding='utf-8') as fh:
            json.dump(posts, fh, indent=1, ensure_ascii=False)
        next_url = next_page_url(url, raw)
        if not next_url or not items:
            print(f'{lang}: no more pages', flush=True)
            break
        url = next_url
        with open(out_path + '.cursor', 'w') as fh:
            fh.write(url)
        if items and min(p['timestamp_ms'] for p in items) < CUTOFF_MS:
            print(f'{lang}: reached cutoff', flush=True)
            break
        time.sleep(_FLAGS['page_spacing_seconds'])
    return posts


def main():
    langs = sys.argv[1:] or ['EN', 'JP', 'KR']
    for lang in langs:
        posts = hunt_timeline(lang)
        print(f"{lang}: {len(posts)} posts total, "
              f"{posts[0]['date_utc'] if posts else '-'} .. "
              f"{posts[-1]['date_utc'] if posts else '-'}", flush=True)


if __name__ == '__main__':
    main()
