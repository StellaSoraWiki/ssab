# SPDX-License-Identifier: CC0-1.0

"""Fetch Bilibili opus feed pages and post details."""

import json
import os
import subprocess
import time
from datetime import datetime, timezone

from core.config import load_flags
from core.http import browser_ua
from core.storage import is_record, load_json, load_records, save_json, save_records

_FLAGS = load_flags("connectors/bilibili")
MID = os.getenv("BILIBILI_MID", "")
ACCOUNT = os.getenv("BILIBILI_ACCOUNT", "")
API = _FLAGS["api_base"]
FEED_URL = API + _FLAGS["feed_path"] + "?host_mid=" + MID
DETAIL_URL = API + _FLAGS["detail_path"] + "?id="
SPACE_URL = f"{_FLAGS['space_base']}/{MID}"

BROWSER_UA = browser_ua()
HEADERS = [
    "-H",
    f"Referer: {SPACE_URL}",
    "-H",
    "Accept: application/json, text/plain, */*",
    "-H",
    "Accept-Language: zh-CN,zh;q=0.9",
]
SPACING_S = _FLAGS["spacing_seconds"]
TRIES = _FLAGS["transport_attempts"]
BLOCK_CODES = tuple(_FLAGS["block_codes"])
RETRY_CODES = tuple(_FLAGS["retry_codes"])
BACKOFF_START_S = _FLAGS["backoff_start_seconds"]
BACKOFF_MAX_S = _FLAGS["backoff_cap_seconds"]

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
        r = subprocess.run(
            [
                "curl",
                "-s",
                "-m",
                str(_FLAGS["timeout_seconds"]),
                "-A",
                BROWSER_UA,
                *HEADERS,
                url,
            ],
            capture_output=True,
        )
        if r.returncode == 0 and r.stdout:
            try:
                obj = json.loads(r.stdout.decode("utf-8", "replace"))
            except ValueError:
                obj = None
            if isinstance(obj, dict) and "code" in obj:
                return obj
        if i == TRIES - 1:
            raise BiliAbort(
                f"curl/JSON failed after {TRIES} tries: {url} "
                f"rc={r.returncode} {r.stderr[:200]!r}"
            )
        print(f"  transport retry {i + 1}: {url[:90]}", flush=True)
        time.sleep(_FLAGS["transport_retry_seconds"])
    raise AssertionError("unreachable")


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
        code = obj.get("code")
        if code not in RETRY_CODES:
            return obj
        attempt += 1
        if max_retries is not None and attempt > max_retries:
            raise BiliBlocked(
                f"{what}: still code {code} "
                f'({obj.get("message")}) after '
                f"{max_retries} backoff retries"
            )
        print(
            f'  {what}: code {code} ({obj.get("message")}) -- '
            f"backoff {wait}s, retry {attempt}",
            flush=True,
        )
        time.sleep(wait)
        wait = min(wait * 2, BACKOFF_MAX_S)


def fetch_feed_page(offset, max_retries=None):
    """One opus feed page -> (items, next_offset, has_more). Risk /
    rate codes are retried with exponential backoff (see
    backoff_retry); any other code != 0 aborts."""
    if not MID:
        raise BiliAbort("Set BILIBILI_MID to fetch the opus feed")
    url = FEED_URL + (f"&offset={offset}" if offset else "")
    obj = backoff_retry(url, "feed", max_retries=max_retries)
    if obj.get("code") != 0:
        raise BiliAbort(
            f'feed returned code {obj.get("code")}: ' f'{obj.get("message")} ({url})'
        )
    data = obj.get("data") or {}
    return data.get("items") or [], data.get("offset"), bool(data.get("has_more"))


def fetch_detail(opus_id, max_retries=None):
    """One detail call -> (pub_ts_seconds, [image urls]).

    Risk / rate codes are retried with exponential backoff (see
    backoff_retry); DetailFailed on any other failure (other code,
    missing pub_ts) so the caller skips the post.
    Image fallback chain: draw items' src -> opus pics' url -> [] (the
    caller then falls back to the feed cover).
    """
    obj = backoff_retry(
        DETAIL_URL + opus_id, f"detail {opus_id}", max_retries=max_retries
    )
    code = obj.get("code")
    if code != 0:
        raise DetailFailed(f'detail code {code}: {obj.get("message")}')
    try:
        item = obj["data"]["item"]
        modules = item["modules"]
        pub_ts = int(modules["module_author"]["pub_ts"])
        major = (modules.get("module_dynamic") or {}).get("major") or {}
    except (KeyError, TypeError, ValueError) as exc:
        raise DetailFailed(f"detail for {opus_id} unparsable: {exc!r}")
    if not pub_ts:
        raise DetailFailed(f"detail for {opus_id} has no pub_ts")
    images = []
    draw = major.get("draw") or {}
    images = [p["src"] for p in draw.get("items") or [] if p.get("src")]
    if not images:
        opus = major.get("opus") or {}
        images = [p["url"] for p in opus.get("pics") or [] if p.get("url")]
    return pub_ts, images


def iso_from_ms(ms):
    """Format epoch milliseconds as a UTC timestamp."""
    return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )


def build_record(feed_item, pub_ts, images):
    opus_id = str(feed_item["opus_id"])
    if not images:
        cover = (feed_item.get("cover") or {}).get("url")
        images = [cover] if cover else []
    ms = pub_ts * 1000
    return {
        "account": ACCOUNT,
        "id": opus_id,
        "timestamp_ms": ms,
        "date_utc": iso_from_ms(ms),
        "text": feed_item.get("content") or "",
        "images": images,
        "videos": [],
        "url": f"{_FLAGS['post_base']}/{opus_id}",
    }


def meta_name_for(out_name):
    if out_name.endswith(".json"):
        return out_name[: -len(".json")] + ".meta.json"
    return out_name + ".meta.json"


def load_existing(out_name, meta_name):
    if is_record(out_name):
        checkpoint = load_records(out_name, meta_name)
        if meta_name not in checkpoint and not is_record(meta_name):
            try:
                checkpoint[meta_name] = load_json(meta_name)
            except FileNotFoundError:
                pass
    else:
        checkpoint = {}
        for name in (out_name, meta_name):
            try:
                checkpoint[name] = load_json(name)
            except FileNotFoundError:
                pass
    records = checkpoint.get(out_name, {}).get("CN") or []
    return {r["id"]: r for r in records}, checkpoint.get(meta_name, {})


def save_checkpoint(out_name, meta_name, records, meta):
    if out_name == meta_name:
        raise ValueError("pool and metadata names must differ")
    pool = {"CN": records}
    if is_record(out_name):
        save_records({out_name: pool, meta_name: meta})
    else:
        save_json(out_name, pool)
        save_json(meta_name, meta)


def poll(source_key, source, state, *, backfill=False, pause_seconds=0.0,
         page_size=100, max_pages=None, on_record=None):
    """Poll the CN opus feed incrementally; return (records, next_state).

    Pages run newest first and stop after the first page whose
    posts are all already in the pool (the pool is backfilled, so
    anything older is already stored). One detail call runs per new
    post, and records land in the same shape as the Pacchi pools.
    Risk and rate codes retry with the bounded backoff
    (poll_retries); a feed or detail call that stays blocked is
    reported in the next state under "errors" and the poll keeps
    what it has. A pool whose backfill is incomplete is not polled;
    the skip is reported the same way. 图文 only: video posts are
    not covered by this route (see docs/BILIBILI_CN.md). Emitted
    records are the pool record dictionaries plus a "post_id"
    entry naming the post ID. Storage stays with the caller: the
    poll only reads the existing pool to learn what is known.
    """
    out_name = "cn_posts_bilibili.json"
    meta_name = meta_name_for(out_name)
    known, meta = load_existing(out_name, meta_name)
    if not meta.get("backfill_complete"):
        return [], {
            "seen_ids": sorted(known),
            "errors": [
                [
                    "cn_poll_skipped",
                    "CN pool backfill is not complete; the tracker "
                    "poll only runs on a backfilled pool",
                ]
            ],
            "new_ids": [],
        }
    known_at_start = set(known)
    new_ids = []
    errors = []
    records = []

    def emit(record):
        if on_record is not None:
            on_record(record)
        else:
            records.append(record)

    blocked_details = 0
    offset = None
    for page_no in range(1, _FLAGS["poll_pages"] + 1):
        try:
            items, offset, has_more = fetch_feed_page(
                offset, max_retries=_FLAGS["poll_retries"]
            )
        except BiliBlocked as ex:
            errors.append(
                ["cn_fetch_blocked", f"CN feed page {page_no}: {ex}"]
            )
            break
        except BiliAbort as ex:
            errors.append(
                ["cn_fetch_failed", f"CN feed page {page_no}: {ex}"]
            )
            break
        page_ids = [str(it["opus_id"]) for it in items]
        for it in items:
            pid = str(it["opus_id"])
            if pid in known:
                continue
            try:
                pub_ts, images = fetch_detail(
                    pid, max_retries=_FLAGS["poll_retries"]
                )
            except BiliBlocked as ex:
                blocked_details += 1
                errors.append(["cn_detail_blocked", f"CN post {pid}: {ex}"])
                if blocked_details >= _FLAGS["blocked_detail_limit"]:
                    break
                continue
            except DetailFailed as ex:
                errors.append(["cn_detail_failed", f"CN post {pid}: {ex}"])
                continue
            record = build_record(it, pub_ts, images)
            known[pid] = record
            new_ids.append(pid)
            emit({**record, "post_id": pid})
        print(
            f"fetch CN page {page_no}: {len(items)} items, "
            f"{len(new_ids)} new to pool so far",
            flush=True,
        )
        if blocked_details >= _FLAGS["blocked_detail_limit"]:
            print("CN poll aborted: repeated blocked detail calls", flush=True)
            break
        if not items or not has_more:
            break
        if page_ids and all(p in known_at_start for p in page_ids):
            print("fetch CN: page of only known ids -- incremental stop",
                  flush=True)
            break
    return records, {
        "seen_ids": sorted(known),
        "errors": errors,
        "new_ids": sorted(new_ids),
    }
