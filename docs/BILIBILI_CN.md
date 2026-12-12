# The Bilibili Chinese-language source

This page is an internal reference for developers who maintain the
Chinese-language post workflow. It explains how ssab reads
Bilibili, what it stores, and where the limits are. If you
only want to run the fetch, skip to
[fetch Chinese posts](#fetch-chinese-posts).

## How ssab reads Bilibili

ssab reads two things from Bilibili: the account's post feed
and a detail page for each post. Requests use a
browser-style user agent, the source account's page as the
referer, and `zh-CN` as the accepted language.

ssab reads the feed page by page, following the offset each
page returns, until there are no items left. The feed gives
each post's text and a cover image, but no publication time.
The detail page gives the time and the complete image list.
When a detail page has no text, ssab keeps the text from
the feed. Chinese text is stored exactly as Bilibili
returns it.

## What ssab stores for each post

*   **`account`** holds the source account name from the
    source definition.
*   **`id`** holds the feed's post ID, stored as text.
*   **`timestamp_ms`** holds the publication time from the
    detail page, in milliseconds since the Unix epoch.
*   **`date_utc`** holds the same time in UTC, in ISO 8601
    format.
*   **`text`** holds the feed's text, unchanged.
*   **`images`** holds the detail page's images, in order.
    If the detail page has none, ssab uses the cover image
    from the feed.
*   **`videos`** is always an empty list, because this
    source covers image posts only.
*   **`url`** holds the post's Bilibili address.

If a detail request still fails after retries, or returns no
publication time, ssab skips that post for this run and
reports it as a problem. ssab never invents one.

ssab stores the posts in `data/ssab.db`, in the same record
format as every other source, together with the feed
position and backfill progress. You'll find the older JSON
file names that still appear in the data in
[what's in the data directory](../data/README.md).

## Fetch Chinese posts

Show every option the fetch command accepts.

```bash
uv run -m pipelines.posts.cn.cn_step2_hunt_bilibili --help
```

Fetch new Chinese posts.

```bash
uv run -m pipelines.posts.cn.cn_step2_hunt_bilibili
```

You can also scan a limited number of pages, count posts
without storing them, or resume a backfill you interrupted.
ssab saves its progress after each feed page, so a resumed
run picks up where the last one stopped. When Bilibili asks
ssab to slow down, it waits longer between retries, up to a
limit.

## What this source doesn't do

This source covers image posts only. It doesn't fetch
video posts or edit wiki pages. The post pipeline matches
Chinese posts to their counterparts in other languages and
files them.
