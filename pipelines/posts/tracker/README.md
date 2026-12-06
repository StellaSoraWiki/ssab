# posts/tracker — daily tracker

`tracker_main` is the incremental tracker. Its feeds are registry
sources in `sources/posts.yaml`: one Pacchi timeline per language, one
Pacchi search per series and language, and the Bilibili feed for Chinese
posts. The runtime polls them through a sink that merges records into
the post pools, newest-first, stopping when it reaches known posts.
Matching and row planning build a plan, and the publisher applies the
plan's file uploads and page edits. Source pools are backfilled
separately:

- Pacchi series searches and the configured English, Japanese, and Korean
  account timelines,
- the Bilibili feed for Chinese posts (`x/polymer/web-dynamic/v1/opus/feed/space`
  for the Chinese account, plus one detail call per new post), appended to
  the Chinese post pool in `data/ssab.db` using the shared post record format. The
  Bilibili route covers image posts; video posts are not covered (see
  `docs/BILIBILI_CN.md`).

Pacchi polling is gated by the `poll_enabled` flag in
`flags/connectors/pacchi.yaml`. With the flag off, Pacchi sources are
skipped and a missing Pacchi configuration is not fatal.

`grok_ingest` lands fed Grok raw dumps in the timeline pools. It
copies the file verbatim into `data/grok_raw/`, polls the
grok-x-mcp-2026-12 sources through the runtime, parses each block
with the format parser, and merges new posts into the per-language
timeline pools, printing one JSON summary line. It does no wiki
work; the tracker files the pooled posts on its own runs.

```sh
uv run python -m pipelines.posts.tracker.grok_ingest FILE [--dry-run]
```

The tracker narrows candidates by language and post time, then calls
`sigmatch score` to compare wavelet hashes (wHash). It uses Hamming distance
for still images and video frames, and mean Hamming distance across eight
aligned frames for GIFs. The tracker uses the scores with its existing
series, time, and match-margin rules.

The tracker uploads matched posts in their source format and adds them to
the appropriate wiki pages. It reports unmatched posts for review.

Build the Go scorer and run the tracker from the repository root.

```sh
(cd tools/sigmatch && go build -o sigmatch .)
uv run -m pipelines.posts.tracker.tracker_main
```

The container build includes the scorer. Set `SSAB_SIGMATCH_BINARY` to use a
different binary. The score thresholds are in `flags/core/sigmatch.yaml`.
The tracker saves its state and
report in `data/ssab.db`. A run with `--dry-run` skips wiki writes and can
refresh local post pools and the tracker report.
