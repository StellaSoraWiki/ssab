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
import html as html_mod
import re, sys, os, time
import urllib.parse

from shared import common as posts_common  # noqa: E402
from shared.common import ACCOUNTS, DATA, PACCHI, PacchiError, curl_bytes, snowflake_ms  # noqa: E402
from posts.odyssey.step2_hunt import parse_items  # noqa: E402

from shared.config import load_flags

_FLAGS = load_flags('posts')

CUTOFF_MS = _FLAGS['smp_timeline_cutoff_ms']
MAX_PAGES = _FLAGS['smp_timeline_pages']


def fetch_page(url):
    """Profile pages intermittently come back empty or time out; retry
    with backoff. Returns '' only after all retries fail (the caller
    checkpoints what it has and can be re-run to resume). PacchiError
    (curl_bytes' capped exponential-backoff budget exhausted)
    propagates: the caller records it and moves on."""
    raw = ''
    for i in range(_FLAGS['page_fetch_attempts']):
        try:
            raw = curl_bytes(url).decode('utf-8', 'replace')
        except PacchiError:
            raise
        except RuntimeError as ex:
            print(f'  curl failed ({ex}); retry {i + 1}', flush=True)
            time.sleep(_FLAGS['page_transport_backoff_seconds'] * (i + 1))
            continue
        if 'timeline-item' in raw:
            return raw
        print(f'  empty page, retry {i + 1}: {url[:80]}', flush=True)
        time.sleep(_FLAGS['page_empty_backoff_seconds'] * (i + 1))
    return raw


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
        raw = fetch_page(url)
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
        m = re.search(r'<div class="show-more"><a href="([^"]+)">', raw)
        if not m or not items:
            print(f'{lang}: no more pages', flush=True)
            break
        url = urllib.parse.urljoin(url, html_mod.unescape(m.group(1)))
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
