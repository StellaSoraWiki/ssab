# Sticker pack uploads

Uploads a sticker pack in native format, with `{{Sticker}}`
and its categories. Creates the pack category page if missing.

## Run it

```sh
uv run -m pipelines.stickers.uploads.upload_main 17
uv run -m pipelines.stickers.uploads.upload_main 17 --apply
```

No `--apply`, no wiki writes. `wiki_writes` overrides
`--apply`.

Images come from `SSAB_STICKER_DIR` (default `./unpacked`)
under `pack<N>/<lang>/`. Each pack needs a `pack<N>_data.py`
module here. `match`, `match_pack`, and `sheets` match sheet
images to stickers.

## Exceptions

Files already on the wiki are skipped. A missing source image
stops the run. Fix the pack data. Never guess.

## Configuration

*   `flags/sources/stickers.yaml`: switches, category formats.
*   `core/edit-summaries.yaml`: edit summaries.
