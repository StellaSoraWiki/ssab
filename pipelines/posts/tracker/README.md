# Daily tracker

Run the tracker every day. It adds new official posts
and videos to the wiki for you.

Here's what it does:

*   Checks each source in `sources/posts.yaml` for new
    posts.
*   Stores those posts on this computer.
*   Finds each post's counterpart in other languages.
    A counterpart is the same post in another language.
*   Uploads the images and videos and adds a row for
    each post to the right wiki page.

While the Bilibili source is turned on, the tracker also
matches Chinese posts as counterparts, but Bilibili
covers only posts with images. If a counterpart shows up
late, the tracker adds it on a later run, and it adds
the videos after the posts. For details, see
[the Bilibili source notes](../../../docs/BILIBILI_CN.md)
and [videos on wiki pages](../../videos/README.md).

## Add today's posts and videos

This step is optional. If you have a Grok dump to add,
start here, replacing `<file>` with its path.

Ingest a dump of data from Grok.

```bash
uv run python -m pipelines.posts.tracker.grok_ingest <file> --apply
```

The tracker stores those posts on this computer and
saves an exact copy of your file in `data/grok_raw/`.
The wiki doesn't change yet.

See what today's run would change on the wiki.

```bash
uv run python -m pipelines.posts.tracker.tracker_main
```

The preview still updates the stored posts and the report
on this computer, but the wiki doesn't change.

Add today's posts and videos to the wiki.

```bash
uv run python -m pipelines.posts.tracker.tracker_main --apply
```

The tracker checks a source only while `poll_enabled` is
turned on in its connector's settings. Turn a source off
and the tracker skips it without complaining about the
missing settings.

## If something goes wrong

The tracker narrows the possible counterparts by language
and time first, then compares their images with
`sigmatch`. If it can't find exactly one counterpart for
a post, it reports that post in `data/ssab.db` for you
to sort out. It never guesses which counterpart is
right.

## Settings you might change

*   **`sources/posts.yaml`**. Choose which sources the
    tracker checks.
*   **`flags/sources/posts.yaml`**. Choose which series
    and languages to include, and turn parts of the run
    on or off.
*   **`flags/core/sigmatch.yaml`**. Set how close two
    images must be to count as the same image. Build
    the matcher with `just setup`, or point
    `SSAB_SIGMATCH_BINARY` at your own build.
