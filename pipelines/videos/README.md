# Videos on wiki pages

You don't need these commands for new videos. The daily
tracker already adds new official videos to Trekker,
Runic Disc, and event pages as YouTube and Bilibili
embeds, working from the English posts stored on this
computer.

Use the commands here to catch up on older videos. Pick
the alternative you need. The trial and backfill each
come as a pair: preview first, then run it.

## Catch up on older videos

Load channel listings you've already saved. Replace
`<directory>` with the folder that holds the listings.

```bash
uv run python -m pipelines.videos.main import-listings <directory>
```

Check the channels for new uploads and store the results
on this computer.

```bash
uv run python -m pipelines.videos.main poll
```

See what a small trial run would change on the wiki,
page by page.

```bash
uv run python -m pipelines.videos.main pilot
```

Run the same trial and add those videos to the wiki.

```bash
uv run python -m pipelines.videos.main pilot --apply
```

See what a backfill would change. A backfill catches up
on older videos. To limit it to one kind of video, add
`--kind <kind>` to the command, using `trekker_pv`,
`trekker_call`, `disc_preview`, `event_pv`, or
`guild_intro`.

```bash
uv run python -m pipelines.videos.main backfill
```

Run the same backfill and add those videos to the wiki.

```bash
uv run python -m pipelines.videos.main backfill --apply
```

## If something goes wrong

If a video is missing in one language, the tracker keeps
trying on later runs. Once the waiting period in the
settings ends, it reports the video on a line starting
with `EXCEPTION`.

If a video's name isn't what the tracker expects, fix it
in `aliases.yaml` or `overrides.yaml`. Don't change the
code.

## Settings you might change

*   **`sources/videos.yaml`**. Choose which channels the
    tracker checks.
*   **`aliases.yaml`**. Tell the tracker what name to
    expect for a video.
*   **`overrides.yaml`**. Name the exact video to use
    when the tracker can't match one on its own.
