# Bilibili Chinese-language source

The Chinese-language post workflow reads the Bilibili opus
feed and detail endpoint. It stores records in the same
shape as other post pools and keeps Chinese text unchanged.

## Endpoints

Requests use a browser-style user agent, the source account
page as the referer, and `zh-CN` as the accepted language.
The feed is read page by page, using the returned offset,
until the service reports that no more items remain. Feed
records provide text and a cover image but no publication
time. The detail endpoint provides the time and the complete
image list; draw records may omit text, so the workflow
uses the feed text.

## Record mapping

| Field | Value |
| --- | --- |
| `account` | Configured source account name |
| `id` | Feed `opus_id`, stored as text |
| `timestamp_ms` | Detail publication time, Unix ms |
| `date_utc` | UTC time in ISO 8601 format |
| `text` | Feed content, unchanged |
| `images` | Detail images in source order, with feed |
| | cover as fallback |
| `videos` | Empty list |
| `url` | Bilibili opus URL for the record |

If a detail request still fails after retries, or has no
publication time, the record is skipped for that run and
reported. The workflow does not invent times.

## Storage

The post pool is stored in `data/ssab.db`. Feed pagination
and backfill details are stored with the pool. Legacy JSON
compatibility names are documented in
[`data/README.md`](../data/README.md).

## Run

Show every option for fetching Chinese posts:

```bash
uv run -m pipelines.posts.cn.cn_step2_hunt_bilibili --help
```

Fetch new Chinese posts:

```bash
uv run -m pipelines.posts.cn.cn_step2_hunt_bilibili
```

The command can scan a limited number of pages, count posts
without storing them, and resume an interrupted backfill.
Progress is saved after each completed feed page. When the
service asks it to slow down, it waits longer between
retries, up to a limit.

## Scope and limits

The source workflow covers image posts. It does not fetch
video posts or edit wiki pages. Matching and filing are
handled by the post pipeline.
