# Daily tracker

**Routine. Plans by default. `--apply` writes.**

Files new official posts and videos. Polls
`sources/posts.yaml` into the post pools, matches
counterparts, plans uploads and row edits, and publishes.

Chinese posts match as a counterpart while the Bilibili poll
is enabled. Late counterparts fill in on later runs. Bilibili
covers image posts only. See `docs/BILIBILI_CN.md`. Video
filing runs after the tracker checkpoint. See
[videos](../../videos/README.md).

## Run the tracker

Ingest a dump of data from Grok:

```bash
uv run python -m pipelines.posts.tracker.grok_ingest FILE --apply
```

File new posts and videos:

```bash
uv run python -m pipelines.posts.tracker.tracker_main --apply
```

Drop `--apply` to preview. Plan runs can still refresh local
pools and the report. Ingest archives the fed file verbatim in
`data/grok_raw/` and does no wiki work.

Polling is gated by `poll_enabled` in the connector flags.
Off means skipped, and missing config is not fatal.

## Handle exceptions

Candidates are narrowed by language and time, then scored by
`sigmatch` wHash. Unmatched and ambiguous posts are reported
in `data/ssab.db`, never guessed.

## Configure the tracker

*   **`sources/posts.yaml`**. Sources. `just list-sources`
    lists them.
*   **`flags/sources/posts.yaml`**. Series, languages,
    switches.
*   **`flags/core/sigmatch.yaml`**. Score thresholds. Build
    with `just setup`, or set `SSAB_SIGMATCH_BINARY`.
