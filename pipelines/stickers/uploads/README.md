# Sticker pack uploads

Uploads one sticker pack in its native format, with
`{{Sticker}}` and its categories. Creates the pack category
page if it is missing.

## Run an upload

See what uploading pack 17 would do:

```bash
uv run -m pipelines.stickers.uploads.upload_main 17
```

Upload pack 17 to the wiki:

```bash
uv run -m pipelines.stickers.uploads.upload_main 17 --apply
```

Images come from `SSAB_STICKER_DIR` (default `./unpacked`)
under `pack<N>/<lang>/`. Each pack needs a `pack<N>_data.py`
module here. `match`, `match_pack`, and `sheets` match sheet
images to stickers.

## Handle exceptions

Files already on the wiki are skipped. A missing source image
stops the run. Fix the pack data. Never guess.

## Configure uploads

*   **`flags/sources/stickers.yaml`**. Switches and category
    formats.
