# Upload a sticker pack

New pack only. Every sticker in original format,
with `{{Sticker}}` and categories. Missing pack
category page: created.

## Prerequisites

*   Pack images. `pack<pack>/<language>/` under
    `SSAB_STICKER_DIR` (default `./unpacked`).
*   Pack data. `pack<pack>_data.py` here.

## Helpers

*   `match`. Matches the same sticker across EN, JP,
    and KR by image, and writes the upload plan.
*   `match_pack`. Compares local and wiki files for
    one language.
*   `sheets`. Makes a labeled contact sheet per
    language.

## Preview, then upload

Example `17`: replace with yours.

Step 1 of 2. Preview the upload.

```bash
uv run -m pipelines.stickers.uploads.upload_main 17
```

Stop. Check the list against the pack. Missing or
wrong name? Fix images or pack data; rerun step 1.

Step 2 of 2. Upload the pack.

```bash
uv run -m pipelines.stickers.uploads.upload_main 17 --apply
```

## Fix a failed upload

*   Already uploaded. Skipped; rerunning is safe.
*   Missing source image. Upload stops, names it.
    Fix image or data; restart at step 1.

## Settings

*   `flags/sources/stickers.yaml`. Categories and
    formats; rarely changed.
