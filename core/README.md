# Core

Pipelines and connectors depend on core. Core imports neither.

## Write path

*   **`publisher.py`**. The only wiki write path. Refuses
    summaries not in `edit-summaries.yaml`.
*   **`contracts.py`**. Boundary records and plans.
*   **`cli.py`**. Shared `--apply` parsing. Plan by default.
*   **`runtime.py`**. Polls sources into a caller-supplied
    sink.
*   **`registry.py`**. Loads source definitions from
    `sources/`.

## Plumbing

*   **`config.py`**. Loads environment and flags.
*   **`flags_schema.py`**. Validates flags. Bad keys fail
    tests.
*   **`storage.py`**. SQLite records, pools, checkpoints.
*   **`wiki.py`**. MediaWiki queries and bot login.
*   **`wikitext.py`**. Parses and edits wikitext.
*   **`sigmatch.py`**. Calls the Go wHash scorer.
*   **`http.py`**. HTTP transport and user agents.

## Legacy

*   **`media.py`**. Downloads, video frames, legacy
    signatures.
*   **`matching.py`**. Compares legacy signatures.
*   **`migrate_storage.py`**. Migrates legacy JSON to SQLite.
