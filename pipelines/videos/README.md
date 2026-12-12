# Videos on wiki pages

New videos: nothing to run. Tracker adds them to
Trekker, Runic Disc, and event pages as
YouTube/Bilibili embeds.

Older videos only. In order: store, preview, apply.

## Store the uploads

Load saved channel listings from `<directory>` for older
videos.

```bash
uv run python -m pipelines.videos.main import-listings <directory>
```

Poll channels and store new uploads.

```bash
uv run python -m pipelines.videos.main poll
```

## Trial run on a few pages

Preview the trial, page by page.

```bash
uv run python -m pipelines.videos.main pilot
```

Apply the trial.

```bash
uv run python -m pipelines.videos.main pilot --apply
```

## Backfill

Preview the backfill. One kind only: add
`--kind <kind>` — `trekker_pv`, `trekker_call`,
`disc_preview`, `event_pv`, `guild_intro`.

```bash
uv run python -m pipelines.videos.main backfill
```

Apply the backfill.

```bash
uv run python -m pipelines.videos.main backfill --apply
```

## Fix a missing or misnamed video

*   Missing in one language. Retried later;
    `EXCEPTION` line if still missing after 7 days.
*   Unexpected name. Fix `aliases.yaml` or
    `overrides.yaml` in this directory, not the code.

## Settings

*   `sources/videos.yaml`. Channels checked.
*   `aliases.yaml`. Expected name for a video.
*   `overrides.yaml`. Exact video used when matching
    fails.
