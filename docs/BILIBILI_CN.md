# Bilibili Chinese-language source

Internal reference; image posts only, no wiki edits.
Fetching only? Skip to
[fetch Chinese posts](#fetch-chinese-posts).

## Feed and detail pages

*   Feed. Follows each page's offset until empty.
    Text and cover image; no publication time.
*   Detail page. Publication time and complete
    images. No text: keep the feed text.
*   Chinese text. Stored exactly as returned.
*   Requests. Browser-style user agent, account-page
    referer, and `zh-CN` language settings.

## Stored fields

*   `account`. From the source definition.
*   `id`. Feed post ID as text.
*   `timestamp_ms`. Detail-page time, in Unix
    milliseconds.
*   `date_utc`. Same time, in UTC ISO 8601.
*   `text`. Feed text, unchanged.
*   `images`. Detail images in order; none: feed
    cover.
*   `videos`. Always empty.
*   `url`. Bilibili address.

Detail fails after retries, or no time? Skip that
post this run; report the problem. Never invent a
time.

Stored in `data/ssab.db` in shared record format, with
feed position and backfill progress. See
[old JSON names](../data/README.md#old-json-names).

## Fetch Chinese posts

Show every fetch option.

```bash
uv run -m pipelines.posts.cn.cn_step2_hunt_bilibili --help
```

Fetch new Chinese posts.

```bash
uv run -m pipelines.posts.cn.cn_step2_hunt_bilibili
```

*   Options. Limit pages; count without storing;
    resume a backfill. Progress saved per feed page, so
    a resumed run continues where the last stopped.
*   Backoff. On slow-down requests, retry waits grow
    to a limit.

Post pipeline matches Chinese posts to counterparts
and files them.
