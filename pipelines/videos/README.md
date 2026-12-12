# Videos

Attaches official videos to Trekker, Runic Disc, and event
pages as YouTube and Bilibili embeds. Anchors come from pooled
English posts. Routine filing runs inside tracker runs.

## Run it

Standalone commands are for backfill and maintenance:

```sh
uv run python -m pipelines.videos.main import-listings DIR
uv run python -m pipelines.videos.main poll
uv run python -m pipelines.videos.main pilot [--apply]
uv run python -m pipelines.videos.main backfill [--apply] [--kind KIND]
```

No `--apply`, no wiki writes. Planning prints a diff per page.

## Exceptions

Missing languages late-fill, then become exceptions after the
configured wait. Unmatched uploads are exceptions. Fix name
mismatches in `aliases.yaml` or `overrides.yaml`, not code.

## Configuration

*   `sources/videos.yaml`: channel sources.
*   `aliases.yaml`, `overrides.yaml`: name fixes.
*   `core/edit-summaries.yaml`: edit summaries.
