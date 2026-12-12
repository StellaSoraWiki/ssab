# Daily tracker

You'll run the tracker every day. The tracker adds new
official posts and videos to the wiki for you.

Here's what the tracker does for you:

*   Checks each source in `sources/posts.yaml` for new
    posts.
*   Stores the posts on this computer.
*   Finds the counterpart of each post in other
    languages. A counterpart is the same post published
    in another language.
*   Uploads the images and videos, and adds a row for
    each post to the right wiki page.

While the Bilibili source is turned on, the tracker also
matches Chinese posts as counterparts. Bilibili covers
only posts with images. If a counterpart shows up late,
the tracker adds it on a later run. After the tracker
adds the posts, it adds the videos too. For details, see
[the Bilibili source notes](../../../docs/BILIBILI_CN.md)
and [videos on wiki pages](../../videos/README.md).

## Add today's posts and videos

If you have a Grok dump to add, start here. This step is
optional. Replace `<file>` with the path to your dump.

Ingest a dump of data from Grok.

```bash
uv run python -m pipelines.posts.tracker.grok_ingest <file> --apply
```

The tracker stores those posts on this computer and saves
your file exactly as you gave it, in `data/grok_raw/`.
Your wiki doesn't change yet.

See what today's run would change on the wiki.

```bash
uv run python -m pipelines.posts.tracker.tracker_main
```

Even this preview can update the stored posts and the
report on this computer. Your wiki doesn't change.

Add today's posts and videos to the wiki.

```bash
uv run python -m pipelines.posts.tracker.tracker_main --apply
```

The tracker checks a source only while `poll_enabled` is
turned on in that connector's settings. If you've turned
a source off, the tracker skips it, and you won't get an
error about its missing settings.

## If something goes wrong

The tracker compares possible counterparts by language
and time first, then compares their images with
`sigmatch`. If a post has no counterpart, or more than
one possible counterpart, you'll find the post reported
in `data/ssab.db` so you can sort it out. The tracker
never guesses which post matches.

## Settings you might change

*   **`sources/posts.yaml`**. Choose which sources the
    tracker checks.
*   **`flags/sources/posts.yaml`**. Choose the series
    and languages the tracker adds, and turn parts of
    the run on or off.
*   **`flags/core/sigmatch.yaml`**. Set how close two
    images must be to count as the same image. Build
    the matcher with `just setup`, or point
    `SSAB_SIGMATCH_BINARY` at your own build.
