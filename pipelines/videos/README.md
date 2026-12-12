# Videos

New videos are filed as part of each tracker run. The
commands below are for catching up on older videos.

It adds official videos to Trekker, Runic Disc, and event
pages as YouTube and Bilibili embeds. It starts from the
English posts already collected.

## Run the videos pipeline

Load saved channel listings from a directory:

```bash
uv run python -m pipelines.videos.main import-listings DIR
```

Check the channels for new uploads:

```bash
uv run python -m pipelines.videos.main poll
```

Try it on a few pages first:

```bash
uv run python -m pipelines.videos.main pilot [--apply]
```

Catch up on older videos, optionally one kind at a time:

```bash
uv run python -m pipelines.videos.main backfill [--apply] [--kind KIND]
```

For the last two commands, leave out `--apply` to see the
changes it would make, page by page, without touching the
wiki. Add `--apply` to make the changes.

## Handle exceptions

If a language is missing, it waits and tries again on later
runs. After the configured wait, it reports the video as a
problem on a line starting with `EXCEPTION`. Fix name
mismatches in `aliases.yaml` or `overrides.yaml`, not in code.

## Configure the videos pipeline

*   **`sources/videos.yaml`**. The channels to check.
*   **`aliases.yaml`**, **`overrides.yaml`**. Name fixes.
