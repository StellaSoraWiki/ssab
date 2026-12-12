# Videos

**Routine filing runs inside tracker runs. Standalone commands
are for backfill.**

Attaches official videos to Trekker, Runic Disc, and event
pages as YouTube and Bilibili embeds. Anchors come from pooled
English posts.

## Run the videos pipeline

```bash
uv run python -m pipelines.videos.main import-listings DIR
uv run python -m pipelines.videos.main poll
uv run python -m pipelines.videos.main pilot [--apply]
uv run python -m pipelines.videos.main backfill [--apply] [--kind KIND]
```

No `--apply`, no wiki writes. Planning prints a diff per page.

## Handle exceptions

Missing languages late-fill, then become exceptions after the
configured wait. Exceptions print as `EXCEPTION` lines. Fix
name mismatches in `aliases.yaml` or `overrides.yaml`, not
code.

## Configure the videos pipeline

*   **`sources/videos.yaml`**. Channel sources.
*   **`aliases.yaml`**, **`overrides.yaml`**. Name fixes.
