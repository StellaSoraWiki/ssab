"""Step 2: hunt the Stella Odyssey posts on the pacchi service.

Pages the pacchi SEARCH PAGES (HTML) to exhaustion for the three Odyssey
feeds from Stella_Sora_Hotlinks.opml -- EN search "Stella Odyssey",
JP search "ステラぱれーど" (see NOTE in QUERIES: the OPML's ステラぱれぼだ
matches nothing), KR search "스텔라 퍼레이드" -- following the
show-more cursor. Does NOT rely on the 20-item RSS. Collects every post:
account, post ID, snowflake-decoded timestamp, text, image URLs
(pbs.twimg.com, ?name=orig). Read-only.

Usage: python3 step2_hunt.py
Writes data/odyssey_posts.json (one list per language).
"""
import html as html_mod
import re, sys, os, time
import urllib.parse

from shared.common import ACCOUNTS, PACCHI, PacchiError, curl_bytes, post_url, save_json, snowflake_iso, snowflake_ms  # noqa: E402

# NOTE: the OPML's JP query is ステラぱれぼだ, but the JP posts actually use
# ステラぱれーど！ (long-vowel mark) -- the OPML query matches nothing.
# Hunt JP with the posts' real series name; flagged in the run report.
from shared.config import load_flags

_FLAGS = load_flags('posts')

QUERIES = _FLAGS['odyssey_queries']
MAX_PAGES = 40


def content_to_text(inner):
    inner = re.sub(r'<img[^>]*alt="([^"]*)"[^>]*>', r'\1', inner)
    inner = re.sub(r'<br\s*/?>', '\n', inner)
    inner = re.sub(r'<[^>]+>', '', inner)
    text = html_mod.unescape(inner)
    return '\n'.join(line.rstrip() for line in text.split('\n')).strip()


def parse_items(page_html, account):
    posts = []
    chunks = page_html.split('<div class="timeline-item')[1:]
    for chunk in chunks:
        m = re.search(r'href="/' + account + r'/status/(\d+)#m"', chunk)
        if not m:
            continue
        pid = m.group(1)
        cm = re.search(r'<div class="tweet-content[^"]*" dir="auto">(.*?)</div>',
                       chunk, re.S)
        images = [html_mod.unescape(u) for u in
                  re.findall(r'<a class="still-image" href="([^"]+)"', chunk)]
        videos = [html_mod.unescape(u) for u in
                  re.findall(r'<source src="([^"]+)"', chunk)]
        posts.append({
            'account': account,
            'id': pid,
            'timestamp_ms': snowflake_ms(pid),
            'date_utc': snowflake_iso(pid),
            'text': content_to_text(cm.group(1)) if cm else '',
            'images': images,
            'videos': videos,
            'url': post_url(account, pid),
        })
    return posts


def fetch_page(url):
    """Fetch one search page. Pacchi intermittently answers a valid search
    with an empty 'No items found' timeline; retry those with backoff.
    PacchiError (curl_bytes' capped exponential-backoff budget
    exhausted) propagates: the caller records it and moves on."""
    for i in range(5):
        raw = curl_bytes(url).decode('utf-8', 'replace')
        if 'timeline-item' in raw or 'show-more' in raw:
            return raw
        print(f'  empty page, retry {i + 1}: {url[:80]}', flush=True)
        time.sleep(8 * (i + 1))
    return raw


def hunt(lang):
    account = ACCOUNTS[lang]
    q = urllib.parse.urlencode({'f': 'tweets', 'q': QUERIES[lang]})
    url = f'{PACCHI}/{account}/search?{q}'
    seen, posts = set(), []
    for page_no in range(1, MAX_PAGES + 1):
        raw = fetch_page(url)
        items = parse_items(raw, account)
        new = [p for p in items if p['id'] not in seen]
        for p in new:
            seen.add(p['id'])
            posts.append(p)
        print(f'{lang} page {page_no}: {len(items)} items, {len(new)} new, '
              f'total {len(posts)}', flush=True)
        m = re.search(r'<div class="show-more"><a href="([^"]+)">', raw)
        if not m or not items:
            break
        # Show-more hrefs are query-only relative URLs ("?f=tweets&..."):
        # resolve against the current page URL, not the host root.
        url = urllib.parse.urljoin(url, html_mod.unescape(m.group(1)))
        time.sleep(1)
    posts.sort(key=lambda p: p['timestamp_ms'])
    return posts


def main():
    out = {}
    for lang in ('EN', 'JP', 'KR'):
        out[lang] = hunt(lang)
        print(f"{lang}: {len(out[lang])} posts, "
              f"{out[lang][0]['date_utc'] if out[lang] else '-'} .. "
              f"{out[lang][-1]['date_utc'] if out[lang] else '-'}", flush=True)
    save_json('odyssey_posts.json', out)


if __name__ == '__main__':
    main()
