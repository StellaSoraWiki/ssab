# Videos

This workflow attaches official videos to Trekker, Runic Disc, and
event pages as YouTube and Bilibili embeds across languages.

Anchors come from pooled English posts. Counterparts come from the
official YouTube channels and from Bilibili IDs in the Chinese pool.
Tracker runs poll channel RSS feeds. The backfill imports flat
channel listings into the same upload store, so both modes share
matching and rendering.

## Run it

Routine video filing happens inside tracker runs. The standalone
commands are for backfill and maintenance:

```sh
uv run python -m pipelines.videos.main import-listings DIR
uv run python -m pipelines.videos.main poll
uv run python -m pipelines.videos.main pilot [--apply]
uv run python -m pipelines.videos.main backfill [--apply] [--kind KIND]
```

Without `--apply`, planning prints a diff per page and writes
nothing to the wiki. Pass `--apply` to write.

## Exceptions

Matching is title-primary within a window around the anchor.
Partial filing is normal: a missing language late-fills when its
upload appears, and becomes an exception after the configured wait.
Classified uploads that match no anchor are exceptions. Name
mismatches resolve through `aliases.yaml`, never through guesses.
Add new mismatches to `aliases.yaml` or `overrides.yaml`, not to
code.

## Configuration

*   Channel sources are defined in `sources/videos.yaml`.
*   Name fixes live in `aliases.yaml` and `overrides.yaml` in this
    directory.
*   Edit summaries come from `core/edit-summaries.yaml`. Rendering
    is deterministic, so a late-fill re-renders the whole managed
    section.
