"""SMP step 2: hunt the Social Media Posts series' posts on pacchi.

Pages the pacchi SEARCH pages to exhaustion for the OPML feeds covering
Nova Manga, Nova Doodles and Misti's Investigation Journal in EN/JP/KR,
plus extra discovery searches for the two feed-less series (Trekker
Tidbits, Client Observation Report). Every query is verified: if it
returns nothing, recorded fallbacks are tried (the OPML's JP Odyssey
query was broken in exactly this way) and the correction is reported.

Usage: python3 smp_step2_hunt.py
Writes data/smp_posts_search.json: {lang: {query_label: [posts]}} plus a
'_queries' report of what was tried and what worked.
"""
import json, sys, os, time
import urllib.parse

from shared import common as posts_common  # noqa: E402
from shared.common import ACCOUNTS, DATA, PACCHI, PacchiError, curl_bytes, save_json  # noqa: E402
from posts.odyssey.step2_hunt import parse_items  # noqa: E402

from shared.config import load_flags

_FLAGS = load_flags('posts')


def fetch_page(url):
    """Search-page fetch tolerant of pacchi flakiness: retry empty pages
    (step2 semantics) and hard curl failures with backoff; return '' if
    the page cannot be fetched at all (caller keeps what it has).
    PacchiError (curl_bytes' capped exponential-backoff budget
    exhausted) propagates: the caller records it and moves on."""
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
        if 'timeline-item' in raw or 'show-more' in raw:
            return raw
        print(f'  empty page, retry {i + 1}: {url[:80]}', flush=True)
        time.sleep(_FLAGS['page_empty_backoff_seconds'] * (i + 1))
    return raw

MAX_PAGES = _FLAGS['smp_search_pages']

# label -> (lang, [queries in try order]); first non-empty wins.
SEARCHES = _FLAGS['smp_searches']


def hunt_query(lang, query):
    account = ACCOUNTS[lang]
    q = urllib.parse.urlencode({'f': 'tweets', 'q': query})
    url = f'{PACCHI}/{account}/search?{q}'
    seen, posts = set(), []
    for page_no in range(1, MAX_PAGES + 1):
        raw = fetch_page(url)
        items = parse_items(raw, account)
        new = [p for p in items if p['id'] not in seen]
        for p in new:
            seen.add(p['id'])
            posts.append(p)
        print(f'  {lang} q={query!r} page {page_no}: {len(items)} items, '
              f'{len(new)} new, total {len(posts)}', flush=True)
        import re, html as html_mod
        m = re.search(r'<div class="show-more"><a href="([^"]+)">', raw)
        if not m or not items:
            break
        url = urllib.parse.urljoin(url, html_mod.unescape(m.group(1)))
        time.sleep(_FLAGS['page_spacing_seconds'])
    posts.sort(key=lambda p: p['timestamp_ms'])
    return posts


OUT_PATH = os.path.join(DATA, 'smp_posts_search.json')


def main():
    out, report = {}, {}
    if os.path.exists(OUT_PATH):
        with open(OUT_PATH, encoding='utf-8') as fh:
            saved = json.load(fh)
        out, report = saved['searches'], saved['query_report']
        print('resuming; already have:', {k: list(v) for k, v in out.items()},
              flush=True)
    for label, per_lang in SEARCHES.items():
        out.setdefault(label, {})
        for lang, queries in per_lang.items():
            if out[label].get(lang):
                continue
            for query in queries:
                print(f'== {label} {lang}: trying {query!r}', flush=True)
                posts = hunt_query(lang, query)
                report[f'{label}/{lang}/{query}'] = len(posts)
                if posts:
                    out[label][lang] = posts
                    print(f'   -> {len(posts)} posts '
                          f"({posts[0]['date_utc']} .. {posts[-1]['date_utc']})",
                          flush=True)
                    break
                print('   -> empty, trying fallback if any', flush=True)
            save_json('smp_posts_search.json',
                      {'searches': out, 'query_report': report})
    save_json('smp_posts_search.json',
              {'searches': out, 'query_report': report})


if __name__ == '__main__':
    main()
