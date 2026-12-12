# The Bilibili Chinese-language source

This is internal reference for developers maintaining the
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
page returns, until Bilibili says no items remain. The feed
gives each post's text and a cover image, but no publication
time. The detail page gives the time and the complete image
list. Image posts sometimes have no text on their detail
page, so ssab keeps the feed's text. Chinese text is stored
exactly as Bilibili returns it.

## What ssab stores for each post

*   **`account`**. The source account name from the source
    definition.
*   **`id`**. The feed's post ID, stored as text.
*   **`timestamp_ms`**. The publication time from the detail
    page, in milliseconds since the Unix epoch.
*   **`date_utc`**. The same time in UTC, in ISO 8601
    format.
*   **`text`**. The feed's text, unchanged.
*   **`images`**. The detail page's images, in order. If the
    detail page has none, ssab uses the feed's cover image.
*   **`videos`**. Always an empty list. This source covers
    image posts only.
*   **`url`**. The post's Bilibili address.

If a detail request still fails after retries, or returns no
publication time, ssab skips that post for this run and
reports it as a problem. It never invents a time.

Posts go into the shared post collection in `data/ssab.db`,
in the same record format as every other source, along with
the feed position and backfill progress. The older JSON file
names that still appear in the data are listed in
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

It covers image posts only. It doesn't fetch video posts,
and it never edits wiki pages. Matching Chinese posts to
their counterparts in other languages, and filing them, is
the post pipeline's job.
