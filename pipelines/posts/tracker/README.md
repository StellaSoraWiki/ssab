# Daily tracker

The tracker files new official posts on the wiki. It polls the
registry sources in `sources/posts.yaml` (one timeline source per
language, one search source per series and language, and the
Bilibili feed for Chinese posts) through their connectors into the
post pools, newest-first, stopping at known posts. It classifies
and matches eligible posts, plans file uploads and page row edits,
and applies them through the publisher. Source pools are
backfilled separately by the backfill pipelines.

Chinese posts from the Bilibili pool match as a counterpart
language while the Bilibili poll is enabled. A counterpart that
arrives before its English row exists is filled in later by the
late-counterpart pass. The Bilibili route covers image posts.
Video posts are not covered. See `docs/BILIBILI_CN.md`.

Routine video filing also runs inside tracker runs, after the
tracker checkpoint. See the [videos pipeline](../../videos/README.md).

## Run it

Feed any collected raw dumps first, then run the tracker, from the
repository root:

```sh
uv run python -m pipelines.posts.tracker.grok_ingest FILE --apply
uv run python -m pipelines.posts.tracker.tracker_main
uv run python -m pipelines.posts.tracker.tracker_main --apply
```

Without `--apply`, ingest reports what would be inserted and the
tracker plans only. Neither writes to the wiki. A plan run can
still refresh local post pools and the tracker report. Pass
`--apply` to write. The `wiki_writes` switch in
`flags/sources/posts.yaml` overrides `--apply` as a kill switch.

`grok_ingest` copies the fed file verbatim into `data/grok_raw/`,
parses each block, and merges new posts into the per-language
timeline pools, printing one JSON summary line. It does no wiki
work. The tracker files the pooled posts on its own runs.

Timeline and search polling is gated by the `poll_enabled` flag in
the connector flags. With the flag off, those sources are skipped
and missing configuration for them is not fatal.

## Exceptions

The tracker narrows candidates by language and post time, then
calls `sigmatch score` to compare wavelet hashes (wHash). It
uploads matched posts in their source format and adds them to the
appropriate wiki pages. Unmatched and ambiguous posts are reported
as exceptions for human review, never guessed. State, checkpoints,
and the run report are in `data/ssab.db`.

## Configuration

*   Sources are defined in `sources/posts.yaml`. List them with
    `just list-sources`.
*   Series, languages, matching, and switches are in
    `flags/sources/posts.yaml`.
*   Score thresholds are in `flags/core/sigmatch.yaml`. Build the
    scorer with `just setup`, or set `SSAB_SIGMATCH_BINARY` to use
    a different binary.
*   Edit summaries come from `core/edit-summaries.yaml`.
