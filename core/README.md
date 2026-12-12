# Core

The framework. Pipelines and connectors depend on it. It
depends on neither.

*   `cli.py`: shared `--apply` parsing. Plan by default.
*   `config.py`: environment and flags loading.
*   `contracts.py`: boundary records and plans.
*   `flags_schema.py`: flags validation. Bad keys fail tests.
*   `http.py`: HTTP transport and user agents.
*   `matching.py`, `media.py`: legacy signatures, downloads,
    video frames. For backfill scripts.
*   `migrate_storage.py`: legacy JSON to SQLite.
*   `publisher.py`: the only wiki write path. Refuses summaries
    not in `edit-summaries.yaml`.
*   `registry.py`: source definitions from `sources/`.
*   `runtime.py`: polls sources into a caller-supplied sink.
*   `sigmatch.py`: calls the Go wHash scorer.
*   `storage.py`: SQLite records, pools, checkpoints. JSON
    artifacts.
*   `wiki.py`: MediaWiki queries and bot login.
*   `wikitext.py`: wikitext parsing and editing.
