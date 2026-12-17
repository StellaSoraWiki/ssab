# SPDX-License-Identifier: CC0-1.0

"""Fetch and store image posts from the Bilibili opus feed.

The feed provides post text and a cover image. Detail requests provide the
publication timestamp and complete image list. The workflow checkpoints
completed pages and resumes from stored pagination state. Video posts are
not included.
"""

import argparse
import sys
from datetime import datetime, timezone

from connectors.bilibili import (
    ACCOUNT,
    MID,
    BiliAbort,
    DetailFailed,
    build_record,
    fetch_detail,
    fetch_feed_page,
    load_existing,
    meta_name_for,
    save_checkpoint,
)
from core.config import load_flags

SAFETY_MAX_PAGES = load_flags("connectors/bilibili")["backfill_pages"]
DEFAULT_OUT = load_flags("sources/posts")["cn_default_record"]


def count_only(max_pages):
    """Page the feed to exhaustion (or the cap), without detail calls or
    writes. Returns (pages, unique_posts, exhausted)."""
    seen, offset, pages = set(), None, 0
    while pages < (max_pages or SAFETY_MAX_PAGES):
        items, offset, has_more = fetch_feed_page(offset)
        pages += 1
        new = [it for it in items if str(it["opus_id"]) not in seen]
        seen.update(str(it["opus_id"]) for it in items)
        print(
            f"page {pages}: {len(items)} items, {len(new)} new, "
            f"unique total {len(seen)}, has_more={has_more}",
            flush=True,
        )
        if not has_more or not items:
            return pages, len(seen), True
    return pages, len(seen), False


def run(out_name, meta_name, max_pages, full):
    known, meta = load_existing(out_name, meta_name)
    known_at_start = set(known)
    backfill_complete = bool(meta.get("backfill_complete"))
    start_offset = None
    if not backfill_complete and meta.get("feed_offset_cursor"):
        start_offset = str(meta["feed_offset_cursor"])
        print(f"resuming backfill at stored cursor {start_offset}", flush=True)
    early_stop = backfill_complete and not full
    print(
        f"pool: {len(known)} known posts, "
        f"backfill_complete={backfill_complete}, "
        f"early_stop={early_stop}",
        flush=True,
    )

    def checkpoint(done):
        """Write pool + sidecar for everything finished so far, so a
        long backoff or a kill never loses completed pages."""
        recs = sorted(known.values(), key=lambda p: p["timestamp_ms"])
        save_checkpoint(
            out_name,
            meta_name,
            recs,
            {
                "mid": MID,
                "account": ACCOUNT,
                "fetched_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
                "backfill_complete": done,
                "feed_offset_cursor": (
                    None if done else (str(offset) if offset else None)
                ),
                "count": len(recs),
            },
        )
        return recs

    offset, pages, added, skipped = start_offset, 0, 0, []
    exhausted = False
    cap = max_pages or SAFETY_MAX_PAGES
    while pages < cap:
        items, offset, has_more = fetch_feed_page(offset)
        pages += 1
        page_ids = [str(it["opus_id"]) for it in items]
        for it in items:
            pid = str(it["opus_id"])
            if pid in known:
                continue
            try:
                pub_ts, images = fetch_detail(pid)
            except DetailFailed as exc:
                print(f"  SKIP {pid}: {exc}", flush=True)
                skipped.append(pid)
                continue
            known[pid] = build_record(it, pub_ts, images)
            added += 1
        print(
            f"page {pages}: {len(items)} items, +{added} new total, "
            f"has_more={has_more}",
            flush=True,
        )
        if not has_more or not items:
            exhausted = True
            checkpoint(True)
            break
        checkpoint(False)
        if early_stop and page_ids and all(p in known_at_start for p in page_ids):
            print("page of only known ids: incremental stop", flush=True)
            break
    else:
        print(f"page cap {cap} reached", flush=True)

    if exhausted:
        backfill_complete = True
    records = checkpoint(backfill_complete)
    if skipped:
        print(
            f"WARNING: {len(skipped)} post(s) skipped (no timestamp "
            f"obtainable): {skipped}",
            flush=True,
        )
    print(
        f"done: {len(records)} posts in pool, {added} added this run, "
        f"{pages} page(s), backfill_complete={backfill_complete}",
        flush=True,
    )
    return records


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument(
        "--full",
        action="store_true",
        help="page to exhaustion, no all-known early stop",
    )
    ap.add_argument(
        "--max-pages", type=int, default=None, help="cap feed pages fetched this run"
    )
    ap.add_argument(
        "--out",
        default=DEFAULT_OUT,
        help=f"pool name (default {DEFAULT_OUT} in ssab.db); other names write JSON files",
    )
    ap.add_argument(
        "--meta-out",
        default=None,
        help="metadata name (default: derived " "from --out)",
    )
    ap.add_argument(
        "--count-only",
        action="store_true",
        help="page the feed only: count pages/posts, " "no detail calls, no writes",
    )
    args = ap.parse_args()
    meta_name = args.meta_out or meta_name_for(args.out)
    try:
        if args.count_only:
            pages, total, exhausted = count_only(args.max_pages)
            print(
                f"count-only: {pages} page(s), {total} unique posts, "
                f"exhausted={exhausted}",
                flush=True,
            )
        else:
            run(args.out, meta_name, args.max_pages, args.full)
    except BiliAbort as exc:
        print(f"ABORT: {exc}", file=sys.stderr, flush=True)
        sys.exit(1)


if __name__ == "__main__":
    main()
