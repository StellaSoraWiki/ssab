# Videos pipeline

Attaches official videos to Trekker, Runic Disc, and event pages as
YouTube and Bilibili embeds in five languages.

Anchors come from pooled English posts. Counterparts come from the
official YouTube channels and from Bilibili IDs in the Chinese pool.
Tracker runs poll channel RSS feeds; the backfill imports flat
channel listings into the same upload store, so both modes share
matching and rendering.

Matching is title-primary with a 14-day window around the anchor.
Partial filing is normal: a missing language late-fills when its
upload appears, and becomes an exception after seven days.
Classified uploads that match no anchor are exceptions. Name
mismatches resolve through `aliases.yaml`, never through guesses.

Page edits apply through the publisher with the binned summaries in
`core/edit-summaries.yaml`. Rendering is deterministic, so a
late-fill re-renders the whole managed section.

## Commands

```sh
uv run python -m pipelines.videos.main import-listings DIR
uv run python -m pipelines.videos.main poll
uv run python -m pipelines.videos.main pilot [--apply]
uv run python -m pipelines.videos.main backfill [--apply] [--kind KIND]
```

Without `--apply`, planning prints a diff per page and writes
nothing to the wiki.
