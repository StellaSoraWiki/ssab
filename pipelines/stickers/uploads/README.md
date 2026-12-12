# Upload a sticker pack

Use this when a new sticker pack comes out. You'll upload
every sticker in the pack, in its original format, with the
`{{Sticker}}` template and its categories. If the pack
category page doesn't exist yet, the upload creates it.

## Before you start

You need two things ready:

*   The pack images, under `pack<pack>/<language>/` in the
    directory named by `SSAB_STICKER_DIR`. If you haven't set
    that, the upload looks in `./unpacked`.
*   A `pack<pack>_data.py` file in this directory that
    describes the pack.

The `match`, `match_pack`, and `sheets` helpers in this
directory match sheet images to individual stickers.

Category names and formats come from
`flags/sources/stickers.yaml`. You rarely need to touch it.

## Upload the pack

The commands below use pack 17 as an example. Replace `17`
with your pack number.

Step 1 of 2. See what uploading the pack would do.

```bash
uv run -m pipelines.stickers.uploads.upload_main 17
```

Check the list against the pack. If a sticker is missing or
named wrong, fix the images or the pack data file, then run
step 1 again.

Step 2 of 2. Upload the pack to the wiki.

```bash
uv run -m pipelines.stickers.uploads.upload_main 17 --apply
```

## If something goes wrong

The upload skips files that are already on the wiki, so
running it again is safe. If a source image is missing, the
upload stops and tells you. Add the image or fix the pack
data file, then start again from step 1.
