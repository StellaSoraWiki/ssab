# Daily tracker

Files new official posts. Polls `sources/posts.yaml` into the
post pools, matches counterparts, plans uploads and row edits,
and publishes. Video filing runs after the tracker checkpoint.
See [videos](../../videos/README.md).

Chinese posts match as a counterpart while the Bilibili poll
is enabled. Late counterparts fill in on later runs. Bilibili
covers image posts only. See `docs/BILIBILI_CN.md`.

## Run it

```sh
uv run python -m pipelines.posts.tracker.grok_ingest FILE --apply
uv run python -m pipelines.posts.tracker.tracker_main
uv run python -m pipelines.posts.tracker.tracker_main --apply
```

No `--apply`, no wiki writes. Plan runs can still refresh
local pools and the report. `wiki_writes` in
`flags/sources/posts.yaml` overrides `--apply`.

`grok_ingest` archives the fed file verbatim in
`data/grok_raw/` and merges new posts into the pools. It does
no wiki work.

Polling is gated by `poll_enabled` in the connector flags.
Off means skipped, and missing config is not fatal.

## Exceptions

Candidates are narrowed by language and time, then scored by
`sigmatch` wHash. Unmatched and ambiguous posts are reported,
never guessed. State and reports live in `data/ssab.db`.

## Configuration

*   `sources/posts.yaml`: sources. `just list-sources` lists
    them.
*   `flags/sources/posts.yaml`: series, languages, switches.
*   `flags/core/sigmatch.yaml`: score thresholds. Build with
    `just setup`, or set `SSAB_SIGMATCH_BINARY`.
*   `core/edit-summaries.yaml`: edit summaries.
