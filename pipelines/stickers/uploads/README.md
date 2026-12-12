# Sticker pack uploads

This workflow uploads a new sticker pack. Each file is uploaded
in its native format with the `{{Sticker}}` template and its
Stickers, language, pack, and character categories. The pack
category page is created first if missing.

## Run it

Run from the repository root with the pack number:

```sh
uv run -m pipelines.stickers.uploads.upload_main 17
uv run -m pipelines.stickers.uploads.upload_main 17 --apply
```

Without `--apply`, the command prints the plan and writes
nothing to the wiki. Pass `--apply` to upload. The `wiki_writes`
switch in `flags/sources/posts.yaml` overrides `--apply`.

Source images come from `SSAB_STICKER_DIR` (default `./unpacked`)
under `pack<N>/<lang>/`. A pack needs a data module in this
directory (`pack<N>_data.py`) that lists its rows. The `match`,
`match_pack`, and `sheets` helpers match sheet images to
individual stickers. Matching normally goes through the Go
engine in `tools/sigmatch/`.

## Exceptions

Files already on the wiki are skipped. A row whose source image
cannot be found stops the run. Fix the pack data or the source
tree. Never guess which image a row means.

## Configuration

*   Switches and category formats are in
    `flags/sources/stickers.yaml`.
*   Edit summaries come from `core/edit-summaries.yaml`.
