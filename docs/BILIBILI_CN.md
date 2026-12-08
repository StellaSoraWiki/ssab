# Bilibili Chinese-language source

The Chinese-language post workflow reads the Bilibili opus feed and detail
endpoint. It stores records in the same shape as other post pools and keeps
Chinese text unchanged.

## Endpoints

Requests use a browser-style user agent, the source account page as the
referer, and `zh-CN` as the accepted language. The feed is paginated with
the returned offset until the service reports that no more items remain.
Feed records provide text and a cover image but no publication timestamp.
The detail endpoint provides the timestamp and complete image list; draw
records may omit text, so the workflow uses the feed text.

## Record mapping

| Field | Value |
| --- | --- |
| `account` | Configured source account name |
| `id` | Feed `opus_id`, stored as text |
| `timestamp_ms` | Detail publication time in Unix milliseconds |
| `date_utc` | UTC timestamp in ISO 8601 format |
| `text` | Feed content, unchanged |
| `images` | Detail images in source order, with feed cover fallback |
| `videos` | Empty list |
| `url` | Bilibili opus URL for the record |

If a detail request fails after retries or has no publication time, the
record is skipped for that run and reported. The workflow does not invent
timestamps.

## Storage

The post pool is stored in `data/ssab.db`. Feed pagination and backfill
metadata are stored with the pool. Legacy JSON compatibility names are
documented in [`data/README.md`](../data/README.md).

## Run

```sh
uv run -m pipelines.posts.cn.cn_step2_hunt_bilibili --help
uv run -m pipelines.posts.cn.cn_step2_hunt_bilibili
```

The command supports bounded page scans, count-only scans, and resumable
backfills. Progress is checkpointed after each completed feed page. Risk
and rate-limit responses use bounded exponential backoff.

## Scope and limits

The source workflow covers image posts. It does not fetch video posts or
edit wiki pages. Matching and filing are handled by the post pipeline.
