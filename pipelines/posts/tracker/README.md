# Daily tracker

Daily. New official posts and videos. Media
uploaded; row per post.

Counterpart. Same post, another language; matched
and filed together.

## Prerequisites

Build the matcher first. Either:

*   Run `just setup` once.
*   Or set `SSAB_SIGMATCH_BINARY` to your build.

## Optional: ingest a Grok dump first

Replace `<file>` with the dump path. Preview and
apply below.

Local only. Posts stored, exact copy in
`data/grok_raw/`; wiki unchanged.

Ingest the Grok dump.

```bash
uv run python -m pipelines.posts.tracker.grok_ingest <file> --apply
```

## Preview, then apply

Preview today's wiki changes.

```bash
uv run python -m pipelines.posts.tracker.tracker_main
```

Local only. Stored posts and report update; wiki
unchanged.

Apply today's posts and videos.

```bash
uv run python -m pipelines.posts.tracker.tracker_main --apply
```

## Notes

*   Chinese counterparts. Bilibili source on and image
    posts only. Read the [Bilibili
    notes](../../../docs/BILIBILI_CN.md).
*   Late counterpart. Added on a later run.
*   Videos. Added after posts. Read [videos on wiki
    pages](../../videos/README.md).
*   No single counterpart. Reported in `data/ssab.db`
    and never guessed.

## Settings

*   `sources/posts.yaml`. Sources checked.
*   `flags/sources/posts.yaml`. Series, languages, and
    run switches.
*   `flags/connectors/`. A source with `poll_enabled`
    off is skipped silently.
*   `flags/core/sigmatch.yaml`. How close images must be
    to count as the same.
