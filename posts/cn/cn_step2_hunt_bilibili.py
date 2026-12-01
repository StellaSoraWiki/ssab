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
import argparse
import sys
from datetime import datetime, timezone

from shared.bilibili import (
    ACCOUNT, MID, BiliAbort, DetailFailed, build_record, fetch_detail,
    fetch_feed_page, load_existing, meta_name_for,
)
from shared.config import load_flags
from shared.storage import save_json

SAFETY_MAX_PAGES = load_flags('bilibili-scrape')['backfill_pages']
DEFAULT_OUT = 'cn_posts_bilibili.json'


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
