# Upload a sticker pack

Follow this guide when a new sticker pack comes out. You'll
upload every sticker in the pack in its original format, each
with the `{{Sticker}}` template and its categories. If the
pack's category page doesn't exist yet, ssab creates it.

## Before you start

You need two things ready:

*   The pack images, under `pack<pack>/<language>/` in the
    directory that `SSAB_STICKER_DIR` points to. If you
    haven't set it, ssab looks in `./unpacked`.
*   A `pack<pack>_data.py` file in this directory that
    describes the pack.

Use the `match`, `match_pack`, and `sheets` helpers in this
directory to match sheet images to individual stickers.

Category names and formats come from
`flags/sources/stickers.yaml`. You rarely need to change it.

## Upload the pack

These commands use pack 17 as an example. Replace `17` with
your pack number.

Step 1 of 2. See what uploading the pack would do.

```bash
uv run -m pipelines.stickers.uploads.upload_main 17
```

Check the list against the stickers in the pack. If a
sticker is missing or has the wrong name, fix the images or
the pack data file, then run step 1 again.

Step 2 of 2. Upload the pack to the wiki.

```bash
uv run -m pipelines.stickers.uploads.upload_main 17 --apply
```

## If something goes wrong

ssab skips files that are already on the wiki, so running
the upload again is safe. If a source image is missing, ssab
stops and tells you which one. Add the image or fix the pack
data file, then start again from step 1.
