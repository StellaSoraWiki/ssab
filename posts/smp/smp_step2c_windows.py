"""SMP step 2c: deepen the 2025 post pools with windowed searches.

The profile timelines cap out around Jan-May 2026 and the unwindowed
searches are lossy, so the months before that are filled in with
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
common.CACHE = './cache'
from shared.common import ACCOUNTS, DATA, PACCHI, curl_bytes  # noqa: E402
from posts.odyssey.step2_hunt import parse_items  # noqa: E402

MAX_PAGES = 30


def fetch_page(url):
    """Light fetch: 3 attempts, modest backoff; '' on failure."""
    raw = ''
    for i in range(3):
        try:
            raw = curl_bytes(url).decode('utf-8', 'replace')
        except RuntimeError:
            time.sleep(10 * (i + 1))
            continue
        if 'timeline-item' in raw or 'show-more' in raw:
            return raw
        time.sleep(5 * (i + 1))
    return raw


def months(y0, m0, y1, m1):
    y, m = y0, m0
    while (y, m) <= (y1, m1):
        since = f'{y:04d}-{m:02d}-01'
        ny, nm = (y + 1, 1) if m == 12 else (y, m + 1)
        yield since, f'{ny:04d}-{nm:02d}-01'
        y, m = ny, nm


SLICES = []
for s, u in months(2024, 12, 2026, 4):
    SLICES.append(('JP', '4コマ漫画', s, u))
for s, u in months(2025, 1, 2026, 4):
    SLICES.append(('JP', 'ゆるソラ', s, u))
for s, u in months(2025, 10, 2026, 1):
    SLICES.append(('JP', 'ミスティの調査日記', s, u))
for s, u in months(2024, 12, 2025, 7):
    SLICES.append(('JP', '紹介漫画', s, u))
SLICES.append(('JP', '派遣', '2025-09-01', '2025-11-01'))
SLICES.append(('JP', '報告書', '2025-09-01', '2025-11-01'))
for s, u in months(2025, 4, 2025, 12):
    SLICES.append(('KR', '노바 낙서장', s, u))
for s, u in months(2024, 12, 2025, 10):
    SLICES.append(('KR', '여행가 낙서장', s, u))
for s, u in months(2025, 10, 2026, 1):
    SLICES.append(('KR', '미스티의 취재 일기', s, u))
SLICES.append(('KR', '관찰 보고서', '2025-09-01', '2025-10-01'))
SLICES.append(('KR', '관찰 보고서', '2025-10-01', '2025-11-01'))
for s, u in months(2025, 4, 2025, 12):
    SLICES.append(('EN', 'Nova Manga', s, u))
    SLICES.append(('EN', 'Nova Doodles', s, u))
for s, u in months(2025, 10, 2026, 1):
    SLICES.append(('EN', "Misti's Investigation Journal", s, u))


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
        time.sleep(1)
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
