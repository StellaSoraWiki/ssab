# Core pipeline code

- `config.py` loads local environment settings and YAML flags.
- `http.py` provides HTTP transport and user agents.
- `wiki.py` provides MediaWiki queries, bot login, and edit summaries.
  Edit summaries live in `edit-summaries.yaml` in this directory.
- `media.py` caches downloads and extracts video frames. It also computes
  legacy signatures for the backfill scripts.
- `matching.py` compares legacy image signatures for the backfill scripts.
- `sigmatch.py` calls the Go scorer to compare media with wHash.
- `storage.py` reads and writes pipeline records, normalized post pools,
  match rows/verdicts/exceptions, and tracker checkpoints in SQLite, plus
  standalone JSON artifacts.
- `registry.py` loads and validates source definitions from `sources/`.

Service clients live in `connectors/`; sticker filename parsing lives in
`pipelines/stickers/sticker_names.py`. The Go matcher lives in
`tools/sigmatch/`.
