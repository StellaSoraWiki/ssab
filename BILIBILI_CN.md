# Bilibili CN source — 星塔旅人 social posts

The CN leg of the Stella Sora social post pipeline: `scripts/cn_step2_hunt_bilibili.py`
(the CN counterpart of `step2_hunt.py` / `smp_step2_hunt.py`). It fetches the
official CN account's posts into a pool file with **exactly the same record
shape** as the X pools, so a future matcher/tracker can consume it the same way.
All Chinese is kept verbatim, untranslated.

- Account: 星塔旅人 (《星塔旅人》官方账号, Stella Sora CN)
- Bilibili mid: `3546645778139206` — space: https://space.bilibili.com/3546645778139206
- See the accompanying probe report for endpoint details.

## Endpoints (unauthenticated, no cookies / warm-up / WBI signing)

Headers: browser-like User-Agent, `Referer: https://space.bilibili.com/3546645778139206`,
`Accept-Language: zh-CN`. Requests are spaced ~1.2 s and fetched with curl
(the pipeline's `requests` route is proxy-blocked; Bilibili needs its own
headers anyway).

1. **Feed** — `GET https://api.bilibili.com/x/polymer/web-dynamic/v1/opus/feed/space?host_mid=3546645778139206`
   20 posts/page, newest first. Pagination: pass the returned `data.offset`
   back as `&offset=…` until `data.has_more` is false.
   Gives full verbatim text + cover image, but **no timestamp**
   (`pub_time` is always `""`) and only the cover image.
2. **Detail** — `GET https://api.bilibili.com/x/polymer/web-dynamic/v1/detail?id=<opus_id>`
   One call per new post. Gives the timestamp and **all** images.
   For `DYNAMIC_TYPE_DRAW` posts it carries no text — text comes from the feed only.

## Field mapping (Bilibili → pool record)

| Pool field | Source |
|---|---|
| `account` | constant `"星塔旅人"` |
| `id` | feed item `opus_id` (string) |
| `timestamp_ms` | detail `data.item.modules.module_author.pub_ts` (epoch **seconds**, string) × 1000 |
| `date_utc` | `timestamp_ms` formatted UTC `YYYY-MM-DDTHH:MM:SSZ` (same format as `posts_common.snowflake_iso`) |
| `text` | feed item `content`, **verbatim 1:1** — including the trailing `✦了解更多✦` boilerplate footer and literal `网页链接` placeholders (the feed does not expand inline links) |
| `images` | detail `…module_dynamic.major.draw.items[].src`, in order; fallback: `major.opus.pics[].url`; fallback: the feed item's `cover.url` as the sole image |
| `videos` | always `[]` — see Limits |
| `url` | `https://www.bilibili.com/opus/<opus_id>` |

A post whose detail call fails after retries, or whose detail has no
`pub_ts`, is **skipped for that run and reported** — a timestamp is never invented.

## Files

| File | Contents |
|---|---|
| `data/cn_posts_bilibili.json` | pool: `{"CN": [record, …]}` sorted ascending by `timestamp_ms` (mirrors the keyed-by-language shape of `odyssey_posts.json`) |
| `data/cn_posts_bilibili.meta.json` | sidecar: `{mid, account, fetched_at, backfill_complete, feed_offset_cursor, count}` — all Bilibili-specific state lives here, **not** in the pool |

## How to run

```sh
cd scripts
python3 cn_step2_hunt_bilibili.py --count-only     # feed only: count pages/posts to exhaustion, no detail calls, no writes
python3 cn_step2_hunt_bilibili.py --max-pages 2 --out cn_posts_bilibili_test.json   # limited test run (sidecar name derived from --out)
python3 cn_step2_hunt_bilibili.py                  # incremental / resume backfill
python3 cn_step2_hunt_bilibili.py --full           # page to exhaustion, no early stop
```

Incremental logic:

- `backfill_complete` true → page from the top; stop after the first page
  containing only already-known ids (no detail calls for known posts).
- `backfill_complete` false + stored `feed_offset_cursor` → resume paging at
  that cursor (the newer segment is already in the pool); once a run reaches
  exhaustion the backfill is marked complete, and later incremental runs catch
  anything newer from the top.
- `backfill_complete` false, no cursor → page from the top through known ids
  until exhaustion; known ids never stop the paging.
- `--max-pages N` caps a run; stopping on the cap leaves `backfill_complete`
  false and stores the resume cursor.

## How a future matcher / tracker consumes it

Exactly like the X pools: load `data/cn_posts_bilibili.json`, take `["CN"]`,
and each record already has `account / id / timestamp_ms / date_utc / text /
images / videos / url` in the same types and key order as a record from
`odyssey_posts.json` or `smp_posts_timeline_*.json`. A daily tracker would run
the script incrementally (1 feed page in the common case + 1 detail call per
new post) and diff by `id`.

## Limits — read before wiring anything further

- **图文 only, no videos.** the project decision (2026-11-29): "We don't care about
  videos." The opus feed is图文-only in any case, and every video-list route
  (main dynamics feed, WBI-signed space endpoints) is risk-control blocked
  from this machine. `videos` is therefore always `[]`.
- **No wiki wiring yet.** This is fetch/pool integration only. The pool is NOT
  fed into step3 match / step4 plan / step5 apply, and nothing is uploaded.
  Wiring CN into matching/uploading needs the project go-ahead first (CN edit
  summaries etc. are not approved).
- **Risk control = exponential backoff, keep calling** .
  A risk / rate code (`-412` request was banned, `-352 风控校验失败`,
  `-799 请求过于频繁`) on the feed or a detail call retries the SAME
  request after 15s, 30s, 60s, ... capped at 600s, until it succeeds.
  Progress is checkpointed to the pool + sidecar after every feed page,
  so a long backoff never loses finished pages. (The first full-backfill
  attempt, under the old abort-on-risk rule, stopped at page 5 / 100
  posts on a detail `-352`.) These are undocumented public web endpoints
  on a host that already bans this machine's IP on sibling endpoints, so
  a working route today can start returning `-412` at any time.
- **Scale found 2026-11-29:** the feed holds **1,147 posts over 58 pages**
  (count-only run, exhausted). That is above the ~300 threshold set for an
  automatic full backfill, so the canonical pool has **not** been built yet —
  only the test pool below. A full backfill is ~58 feed + ~1,147 detail calls
  at 1.2 s spacing (≈25 min) whenever the maintainer/parent gives the go-ahead:
  `python3 cn_step2_hunt_bilibili.py --full`.

## Test results (2026-11-29)

- `--count-only`: 58 pages, 1,147 unique posts, exhausted, no writes.
- `--max-pages 2 --out cn_posts_bilibili_test.json`: 40 records, 0 skips;
  verified field-for-field (keys, order, types) against a record from
  `data/odyssey_posts.json`; `date_utc` re-derives exactly from
  `timestamp_ms` for every record; sorted ascending, ids unique; text
  byte-identical to the probe's saved feed sample for both sampled posts;
  6 of 40 posts have >1 image from detail (up to 4), the rest 1.
- Resume run (`--max-pages 1`, same `--out`): resumed at the stored cursor,
  +20 older posts → test pool now **60 records, 2026-11-01T10:00:00Z …
  2026-11-29T03:00:00Z**, `backfill_complete: false`, cursor stored.
- Early-stop run (scratch copy with `backfill_complete: true`): stopped after
  1 all-known page, 0 detail calls, 0 added. Scratch files removed afterwards.
