# Videos on wiki pages

You don't need these commands for new videos. The daily
tracker adds new official videos to Trekker, Runic Disc,
and event pages for you, as YouTube and Bilibili embeds.
The tracker starts from the English posts you've already
stored on this computer.

Use the commands here when you want to catch up on older
videos. Each command is an alternative, so pick the one
you need.

## Catch up on older videos

Load channel listings you've already saved. Replace
`<directory>` with the folder that holds the listings.

```bash
uv run python -m pipelines.videos.main import-listings <directory>
```

Check the channels for new uploads and store what you
find on this computer.

```bash
uv run python -m pipelines.videos.main poll
```

See what a small trial run would change on the wiki,
page by page.

```bash
uv run python -m pipelines.videos.main pilot
```

Run the trial for real and add those videos to the wiki.

```bash
uv run python -m pipelines.videos.main pilot --apply
```

See what a backfill would change. A backfill catches up
on older videos. Add `--kind <kind>` if you only want
one kind of video: `trekker_pv`, `trekker_call`,
`disc_preview`, `event_pv`, or `guild_intro`.

```bash
uv run python -m pipelines.videos.main backfill
```

Run the backfill for real and add those videos to the
wiki.

```bash
uv run python -m pipelines.videos.main backfill --apply
```

## If something goes wrong

If a video is missing in one language, the tracker keeps
trying on later runs. After the waiting time in the
settings runs out, you'll see the video reported on a
line starting with `EXCEPTION`.

If a video's name doesn't match the name you expect, fix
the name in `aliases.yaml` or `overrides.yaml`. Don't
change the code.

## Settings you might change

*   **`sources/videos.yaml`**. Choose which channels the
    tracker checks.
*   **`aliases.yaml`**. Map a video name to the name the
    tracker expects.
*   **`overrides.yaml`**. Give the exact video ID for a
    slot the tracker can't match on its own.
