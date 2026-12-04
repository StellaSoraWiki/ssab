# stickers/uploads — pack uploads

Uploads new sticker packs. `upload_main` drives per-pack data modules
(`pack12_data` … `pack17_data`, `names`, `sheets`); `match` / `match_pack`
match sheet images to individual stickers (matching now normally goes
through the Go engine in `tools/sigmatch/`).

Run: `uv run -m pipelines.stickers.uploads.upload_main`.
