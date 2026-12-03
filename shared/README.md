# Shared pipeline code

- `config.py` loads local environment settings and YAML flags.
- `http.py` provides HTTP transport and user agents.
- `pacchi.py` fetches and parses search, timeline, and individual post pages.
- `bilibili.py` fetches opus feed pages and details and handles poll metadata.
- `wiki.py` provides MediaWiki queries, bot login, and edit summaries.
- `media.py` caches downloads and extracts video frames. It also computes
  legacy signatures for the backfill scripts.
- `matching.py` compares legacy image signatures for the backfill scripts.
- `sigmatch.py` calls the Go scorer to compare media with wHash.
- `storage.py` reads and writes pipeline records, normalized post pools, match rows/verdicts/exceptions, and tracker checkpoints in SQLite, plus standalone JSON artifacts.
- `sticker_names.py` parses sticker filenames and provides language categories.

The Go matcher lives in `tools/sigmatch/`.
