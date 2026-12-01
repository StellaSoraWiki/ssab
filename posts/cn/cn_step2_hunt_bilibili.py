"""CN step 2: hunt the 星塔旅人 (Stella Sora CN) posts on Bilibili.

The CN counterpart of step2_hunt.py / smp_step2_hunt.py. Bilibili has no
usable RSS/search mirror for this account, but its public web API serves
the 图文 (opus) dynamics unauthenticated. See
/path/to/bilibili-api-probe/REPORT.md and BILIBILI_CN.md next to the
pipeline root. Two complementary endpoints:

  feed   GET x/polymer/web-dynamic/v1/opus/feed/space?host_mid=<mid>
         -> full verbatim post text + cover image, 20 posts/page,
            data.offset / data.has_more paginate. NO timestamp
            (pub_time is always "") and only the cover image.
  detail GET x/polymer/web-dynamic/v1/detail?id=<opus_id>
         -> modules.module_author.pub_ts (epoch seconds) and ALL images
            in modules.module_dynamic.major.draw.items[].src.
            For DYNAMIC_TYPE_DRAW it carries no text.

So: page the feed, and make one detail call per NEW post. Videos are out
of scope by the project decision ("We don't care about videos") -- the opus
feed is 图文-only anyway, and every video-list route is risk-control
blocked from this machine. Records therefore always have "videos": [].

Risk control : if the feed (or a detail call) answers a Bilibili risk /
rate code -412 / -352 (风控) / -799 (请求过于频繁), the SAME request is
retried after an exponential backoff -- 15s, 30s, 60s, ... capped at
600s -- for as long as it takes; the wait resets after a success.
Progress is checkpointed to the pool + sidecar after every feed page,
so a long backoff (or a kill) never loses finished pages and the next
run resumes at the stored cursor. Transport failures (curl error /
empty / non-JSON) get modest retries, then abort -- the checkpoint
keeps everything up to the last finished page. A post whose detail
fails for a non-risk reason (or has no pub_ts) is SKIPPED for this
run and reported, never given an invented timestamp.

Output pool shape is exactly the existing one (cf. odyssey_posts.json):
data/cn_posts_bilibili.json = {"CN": [record, ...]} sorted ascending by
timestamp_ms, record = {account, id, timestamp_ms, date_utc, text,
images, videos, url}. Bilibili-specific state (backfill progress, feed
cursor) lives in the sidecar data/cn_posts_bilibili.meta.json, NOT in
the pool, so matchers consume the pool like the Pacchi pools.

Incremental behaviour:
  - backfill_complete (sidecar) true  -> page from the top; stop after
    the first page that contains only already-known ids.
  - backfill_complete false + a stored feed_offset_cursor -> resume
    paging at that cursor (the newer segment is already in the pool);
    the next run after completion catches anything newer from the top.
  - backfill_complete false, no cursor -> page from the top through
    known ids until exhaustion; known ids never stop the paging.
  - --full disables the all-known early stop and pages to exhaustion.
  - --max-pages N caps the pages fetched this run; stopping on the cap
    leaves backfill_complete false and stores the resume cursor.

Usage:
  python3 cn_step2_hunt_bilibili.py --count-only   # feed only, no writes
  python3 cn_step2_hunt_bilibili.py --max-pages 2 --out cn_posts_bilibili_test.json
  python3 cn_step2_hunt_bilibili.py                # incremental / backfill
  python3 cn_step2_hunt_bilibili.py --full         # page to exhaustion
"""
import argparse, json, os, subprocess, sys, time
from datetime import datetime, timezone

from shared.common import DATA, browser_ua, load_json, save_json  # noqa: E402

from shared.config import load_flags

_FLAGS = load_flags('bilibili-scrape')
MID = os.getenv('BILIBILI_MID', '')
ACCOUNT = os.getenv('BILIBILI_ACCOUNT', '')
API = _FLAGS['api_base']
FEED_URL = API + _FLAGS['feed_path'] + '?host_mid=' + MID
DETAIL_URL = API + _FLAGS['detail_path'] + '?id='
SPACE_URL = f"{_FLAGS['space_base']}/{MID}"

BROWSER_UA = browser_ua()
HEADERS = [
    '-H', f'Referer: {SPACE_URL}',
    '-H', 'Accept: application/json, text/plain, */*',
    '-H', 'Accept-Language: zh-CN,zh;q=0.9',
]
SPACING_S = _FLAGS['spacing_seconds']
TRIES = _FLAGS['transport_attempts']
BLOCK_CODES = tuple(_FLAGS['block_codes'])
RETRY_CODES = tuple(_FLAGS['retry_codes'])
BACKOFF_START_S = _FLAGS['backoff_start_seconds']
BACKOFF_MAX_S = _FLAGS['backoff_cap_seconds']
SAFETY_MAX_PAGES = _FLAGS['backfill_pages']

DEFAULT_OUT = 'cn_posts_bilibili.json'

_last_request = [0.0]


class BiliAbort(RuntimeError):
    """Risk-control / API error: abort the run, write nothing."""


class DetailFailed(RuntimeError):
    """One post's detail could not be obtained: skip that post."""


class BiliBlocked(RuntimeError):
    """Risk / rate codes persisted past a bounded backoff budget
    (only raised when a caller passes max_retries; the standalone
    hunt keeps retrying by default)."""


def _space():
    wait = SPACING_S - (time.time() - _last_request[0])
    if wait > 0:
        time.sleep(wait)
    _last_request[0] = time.time()


def bili_get_json(url):
    """GET url via curl with the probe headers; return parsed JSON dict.

    Retries transport failures (curl rc != 0, empty body, non-JSON).
    A parsed response is returned as-is -- the caller checks its code,
    because code != 0 must abort (feed) or skip/abort (detail), never
    be retried in a loop.
    """
    for i in range(TRIES):
        _space()
        r = subprocess.run(['curl', '-s', '-m', str(_FLAGS['timeout_seconds']), '-A', BROWSER_UA,
                            *HEADERS, url], capture_output=True)
        if r.returncode == 0 and r.stdout:
            try:
                obj = json.loads(r.stdout.decode('utf-8', 'replace'))
            except ValueError:
                obj = None
            if isinstance(obj, dict) and 'code' in obj:
                return obj
        if i == TRIES - 1:
            raise BiliAbort(f'curl/JSON failed after {TRIES} tries: {url} '
                            f'rc={r.returncode} {r.stderr[:200]!r}')
        print(f'  transport retry {i + 1}: {url[:90]}', flush=True)
        time.sleep(_FLAGS['transport_retry_seconds'])
    raise AssertionError('unreachable')


def backoff_retry(url, what, max_retries=None):
    """Exponential-backoff retry loop for risk / rate codes . Returns the first
    parsed response whose code is NOT a retry code -- the caller still
    handles any other non-zero code. Waits 15s, 30s, 60s, ... capped
    at BACKOFF_MAX_S, resetting is the caller's concern (each call
    starts a fresh sequence after a success). With max_retries=None
    (the standalone hunt) it retries for as long as it takes; a bounded
    caller (the daily tracker) passes max_retries and gets BiliBlocked
    once that many retries have all answered risk / rate codes."""
    wait = BACKOFF_START_S
    attempt = 0
    while True:
        obj = bili_get_json(url)
        code = obj.get('code')
        if code not in RETRY_CODES:
            return obj
        attempt += 1
        if max_retries is not None and attempt > max_retries:
            raise BiliBlocked(f'{what}: still code {code} '
                              f'({obj.get("message")}) after '
                              f'{max_retries} backoff retries')
        print(f'  {what}: code {code} ({obj.get("message")}) -- '
              f'backoff {wait}s, retry {attempt}', flush=True)
        time.sleep(wait)
        wait = min(wait * 2, BACKOFF_MAX_S)


def fetch_feed_page(offset, max_retries=None):
    """One opus feed page -> (items, next_offset, has_more). Risk /
    rate codes are retried with exponential backoff (see
    backoff_retry); any other code != 0 aborts."""
    if not MID:
        raise BiliAbort('Set BILIBILI_MID to fetch the opus feed')
    url = FEED_URL + (f'&offset={offset}' if offset else '')
    obj = backoff_retry(url, 'feed', max_retries=max_retries)
    if obj.get('code') != 0:
        raise BiliAbort(f'feed returned code {obj.get("code")}: '
                        f'{obj.get("message")} ({url})')
    data = obj.get('data') or {}
    return data.get('items') or [], data.get('offset'), bool(data.get('has_more'))


def fetch_detail(opus_id, max_retries=None):
    """One detail call -> (pub_ts_seconds, [image urls]).

    Risk / rate codes are retried with exponential backoff (see
    backoff_retry); DetailFailed on any other failure (other code,
    missing pub_ts) so the caller skips the post.
    Image fallback chain: draw items' src -> opus pics' url -> [] (the
    caller then falls back to the feed cover).
    """
    obj = backoff_retry(DETAIL_URL + opus_id, f'detail {opus_id}',
                        max_retries=max_retries)
    code = obj.get('code')
    if code != 0:
        raise DetailFailed(f'detail code {code}: {obj.get("message")}')
    try:
        item = obj['data']['item']
        modules = item['modules']
        pub_ts = int(modules['module_author']['pub_ts'])
        major = (modules.get('module_dynamic') or {}).get('major') or {}
    except (KeyError, TypeError, ValueError) as exc:
        raise DetailFailed(f'detail for {opus_id} unparsable: {exc!r}')
    if not pub_ts:
        raise DetailFailed(f'detail for {opus_id} has no pub_ts')
    images = []
    draw = major.get('draw') or {}
    images = [p['src'] for p in draw.get('items') or [] if p.get('src')]
    if not images:
        opus = major.get('opus') or {}
        images = [p['url'] for p in opus.get('pics') or [] if p.get('url')]
    return pub_ts, images


def iso_from_ms(ms):
    """Same format as common.snowflake_iso, from an epoch-ms."""
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).strftime(
        '%Y-%m-%dT%H:%M:%SZ')


def build_record(feed_item, pub_ts, images):
    opus_id = str(feed_item['opus_id'])
    if not images:
        cover = (feed_item.get('cover') or {}).get('url')
        images = [cover] if cover else []
    ms = pub_ts * 1000
    return {
        'account': ACCOUNT,
        'id': opus_id,
        'timestamp_ms': ms,
        'date_utc': iso_from_ms(ms),
        'text': feed_item.get('content') or '',
        'images': images,
        'videos': [],
        'url': f"{_FLAGS['post_base']}/{opus_id}",
    }


def meta_name_for(out_name):
    if out_name.endswith('.json'):
        return out_name[:-len('.json')] + '.meta.json'
    return out_name + '.meta.json'


def load_existing(out_name, meta_name):
    pool, meta = {}, {}
    if os.path.exists(os.path.join(DATA, out_name)):
        pool = load_json(out_name)
    if os.path.exists(os.path.join(DATA, meta_name)):
        meta = load_json(meta_name)
    records = pool.get('CN') or []
    return {r['id']: r for r in records}, meta


def count_only(max_pages):
    """Page the feed to exhaustion (or the cap), NO detail calls, NO
    writes. Returns (pages, unique_posts, exhausted)."""
    seen, offset, pages = set(), None, 0
    while pages < (max_pages or SAFETY_MAX_PAGES):
        items, offset, has_more = fetch_feed_page(offset)
        pages += 1
        new = [it for it in items if str(it['opus_id']) not in seen]
        seen.update(str(it['opus_id']) for it in items)
        print(f'page {pages}: {len(items)} items, {len(new)} new, '
              f'unique total {len(seen)}, has_more={has_more}', flush=True)
        if not has_more or not items:
            return pages, len(seen), True
    return pages, len(seen), False


def run(out_name, meta_name, max_pages, full):
    known, meta = load_existing(out_name, meta_name)
    known_at_start = set(known)
    backfill_complete = bool(meta.get('backfill_complete'))
    start_offset = None
    if not backfill_complete and meta.get('feed_offset_cursor'):
        start_offset = str(meta['feed_offset_cursor'])
        print(f'resuming backfill at stored cursor {start_offset}', flush=True)
    early_stop = backfill_complete and not full
    print(f'pool: {len(known)} known posts, '
          f'backfill_complete={backfill_complete}, '
          f'early_stop={early_stop}', flush=True)

    def checkpoint(done):
        """Write pool + sidecar for everything finished so far, so a
        long backoff or a kill never loses completed pages."""
        recs = sorted(known.values(), key=lambda p: p['timestamp_ms'])
        save_json(out_name, {'CN': recs})
        save_json(meta_name, {
            'mid': MID,
            'account': ACCOUNT,
            'fetched_at': datetime.now(timezone.utc).strftime(
                '%Y-%m-%dT%H:%M:%SZ'),
            'backfill_complete': done,
            'feed_offset_cursor': None if done else (
                str(offset) if offset else None),
            'count': len(recs),
        })
        return recs

    offset, pages, added, skipped = start_offset, 0, 0, []
    exhausted = False
    cap = max_pages or SAFETY_MAX_PAGES
    while pages < cap:
        items, offset, has_more = fetch_feed_page(offset)
        pages += 1
        page_ids = [str(it['opus_id']) for it in items]
        for it in items:
            pid = str(it['opus_id'])
            if pid in known:
                continue
            try:
                pub_ts, images = fetch_detail(pid)
            except DetailFailed as exc:
                print(f'  SKIP {pid}: {exc}', flush=True)
                skipped.append(pid)
                continue
            known[pid] = build_record(it, pub_ts, images)
            added += 1
        print(f'page {pages}: {len(items)} items, +{added} new total, '
              f'has_more={has_more}', flush=True)
        if not has_more or not items:
            exhausted = True
            checkpoint(True)
            break
        checkpoint(False)
        if early_stop and page_ids and all(p in known_at_start for p in page_ids):
            print('page of only known ids: incremental stop', flush=True)
            break
    else:
        print(f'page cap {cap} reached', flush=True)

    if exhausted:
        backfill_complete = True
    records = checkpoint(backfill_complete)
    if skipped:
        print(f'WARNING: {len(skipped)} post(s) skipped (no timestamp '
              f'obtainable): {skipped}', flush=True)
    print(f'done: {len(records)} posts in pool, {added} added this run, '
          f'{pages} page(s), backfill_complete={backfill_complete}',
          flush=True)
    return records


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--full', action='store_true',
                    help='page to exhaustion, no all-known early stop')
    ap.add_argument('--max-pages', type=int, default=None,
                    help='cap feed pages fetched this run')
    ap.add_argument('--out', default=DEFAULT_OUT,
                    help=f'pool filename in data/ (default {DEFAULT_OUT})')
    ap.add_argument('--meta-out', default=None,
                    help='sidecar filename in data/ (default: derived '
                         'from --out)')
    ap.add_argument('--count-only', action='store_true',
                    help='page the feed only: count pages/posts, '
                         'no detail calls, no writes')
    args = ap.parse_args()
    meta_name = args.meta_out or meta_name_for(args.out)
    try:
        if args.count_only:
            pages, total, exhausted = count_only(args.max_pages)
            print(f'count-only: {pages} page(s), {total} unique posts, '
                  f'exhausted={exhausted}', flush=True)
        else:
            run(args.out, meta_name, args.max_pages, args.full)
    except BiliAbort as exc:
        print(f'ABORT: {exc}', file=sys.stderr, flush=True)
        sys.exit(1)


if __name__ == '__main__':
    main()
