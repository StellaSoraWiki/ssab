"""SMP step 2c: deepen historical post pools with windowed searches.

To fill gaps left by timeline and unwindowed searches, use
monthly since:/until: search slices per series term and account.
Merges everything found into data/smp_posts_windows_<LANG>.json
(checkpointed; safe to re-run). A slice whose first page cannot be
fetched is left un-done (a later re-run retries it) instead of
stalling the whole run.

Usage: python3 smp_step2c_windows.py
"""
import html as html_mod
import json, os, re, sys, time
import urllib.parse

from shared import common as posts_common  # noqa: E402
from shared.common import ACCOUNTS, DATA, PACCHI, curl_bytes  # noqa: E402
from posts.odyssey.step2_hunt import parse_items  # noqa: E402

from shared.config import load_flags

_FLAGS = load_flags('posts')

MAX_PAGES = _FLAGS['smp_window_pages']


def fetch_page(url):
    """Light fetch: 3 attempts, modest backoff; '' on failure."""
    raw = ''
    for i in range(_FLAGS['window_fetch_attempts']):
        try:
            raw = curl_bytes(url).decode('utf-8', 'replace')
        except RuntimeError:
            time.sleep(_FLAGS['window_transport_backoff_seconds'] * (i + 1))
            continue
        if 'timeline-item' in raw or 'show-more' in raw:
            return raw
        time.sleep(_FLAGS['window_empty_backoff_seconds'] * (i + 1))
    return raw


SLICES = _FLAGS['smp_window_queries']


def hunt_slice(lang, term, since, until):
    """Posts for one slice, or None if the first page cannot be fetched."""
    account = ACCOUNTS[lang]
    q = urllib.parse.urlencode(
        {'f': 'tweets', 'q': f'{term} since:{since} until:{until}'})
    url = f'{PACCHI}/{account}/search?{q}'
    seen, posts = set(), []
    for page_no in range(MAX_PAGES):
        raw = fetch_page(url)
        if not raw:
            return None if page_no == 0 else posts
        items = parse_items(raw, account)
        new = [p for p in items if p['id'] not in seen]
        for p in new:
            seen.add(p['id'])
            posts.append(p)
        m = re.search(r'<div class="show-more"><a href="([^"]+)">', raw)
        if not m or not items:
            break
        url = urllib.parse.urljoin(url, html_mod.unescape(m.group(1)))
        time.sleep(_FLAGS['page_spacing_seconds'])
    return posts


def main():
    pools, done = {}, set()
    for lang in ACCOUNTS:
        path = os.path.join(DATA, f'smp_posts_windows_{lang}.json')
        pools[lang] = {}
        if os.path.exists(path):
            with open(path, encoding='utf-8') as fh:
                saved = json.load(fh)
            pools[lang] = {p['id']: p for p in saved['posts']}
            done |= set(saved['done'])
            print(f'{lang}: resuming, {len(pools[lang])} posts', flush=True)

    def checkpoint(lang):
        path = os.path.join(DATA, f'smp_posts_windows_{lang}.json')
        with open(path, 'w', encoding='utf-8') as fh:
            json.dump({'posts': sorted(pools[lang].values(),
                                       key=lambda p: p['timestamp_ms']),
                       'done': sorted(done)}, fh, indent=1,
                      ensure_ascii=False)

    failed = []
    for lang, term, since, until in SLICES:
        key = f'{lang}|{term}|{since}'
        if key in done:
            continue
        posts = hunt_slice(lang, term, since, until)
        if posts is None:
            failed.append(key)
            print(f'{key}: FIRST PAGE UNFETCHABLE, left for a later run',
                  flush=True)
            continue
        for p in posts:
            pools[lang][p['id']] = p
        done.add(key)
        print(f'{key}: {len(posts)} posts (pool {lang} now '
              f'{len(pools[lang])})', flush=True)
        checkpoint(lang)
    for lang in ACCOUNTS:
        checkpoint(lang)
        print(f'{lang}: window pool {len(pools[lang])} posts', flush=True)
    print('failed slices:', failed, flush=True)


if __name__ == '__main__':
    main()
