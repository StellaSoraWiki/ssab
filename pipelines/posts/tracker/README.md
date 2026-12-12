# Daily tracker

This is the regular daily run. Leave out `--apply` and it
only shows what it would do. Add `--apply` and it makes the
changes on the wiki.

It files new official posts and videos. It checks the sources
in `sources/posts.yaml`, collects the posts, finds the same
post in other languages, works out which files to upload and
which rows to add, and publishes them.

Chinese posts are matched too, while the Bilibili check is
turned on. If another language arrives late, it is filled in
on a later run. Bilibili only covers posts with images. See
`docs/BILIBILI_CN.md`. Videos are filed after the posts. See
[videos](../../videos/README.md).

## Run the tracker

Ingest a dump of data from Grok:

```bash
uv run python -m pipelines.posts.tracker.grok_ingest FILE --apply
```

This only adds the posts to the local collection. It saves
the file exactly as received in `data/grok_raw/` and changes
nothing on the wiki.

File new posts and videos:

```bash
uv run python -m pipelines.posts.tracker.tracker_main --apply
```

Leave out `--apply` to see what it would do first. Even then
it may update the local collection and its report.

Each source is only checked while `poll_enabled` is turned on
in its connector flags. A source that is turned off is
skipped, and missing settings for it are not an error.

## Handle exceptions

Possible matches are narrowed down by language and time, then
compared by image with `sigmatch`. Posts with no match, or
more than one possible match, are reported in `data/ssab.db`
for a person to sort out. They are never guessed.

## Configure the tracker

*   **`sources/posts.yaml`**. The sources to check.
    `just list-sources` lists them.
*   **`flags/sources/posts.yaml`**. Series, languages, and
    switches.
*   **`flags/core/sigmatch.yaml`**. How close images must be
    to count as the same. Build the matcher with
    `just setup`, or set `SSAB_SIGMATCH_BINARY`.
