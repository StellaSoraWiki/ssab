# Shared pipeline code

- `config.py` loads local environment settings and YAML flags.
- `http.py` provides HTTP transport and user agents.
- `pacchi.py` fetches and parses search, timeline, and individual post pages.
- `bilibili.py` fetches opus feed pages and details and handles poll metadata.
- `wiki.py` provides MediaWiki queries, bot login, and edit summaries.
- `media.py` caches downloads and computes image and video signatures.
- `matching.py` compares legacy image signatures.
- `storage.py` reads and writes pipeline records, normalized post pools, match rows/verdicts/exceptions, and tracker checkpoints in SQLite, plus standalone JSON artifacts.
- `sticker_names.py` parses sticker filenames and provides language categories.

`legacy_matcher.py` contains the Python Social Media Posts matching workflow.
The tracker still uses the shared Python signature helpers. The Go matcher
lives in `tools/sigmatch/`.
