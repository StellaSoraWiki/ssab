# Core

The core is the reusable framework. Pipelines and connectors
depend on it. It depends on neither.

*   `cli.py` provides the shared `--apply` parsing. Entry points
    plan by default and write only with `--apply`.
*   `config.py` loads local environment settings and YAML flags.
*   `contracts.py` defines the records that cross layer
    boundaries: raw records, domain records, and plans.
*   `flags_schema.py` validates every flags file. Unknown,
    mistyped, or missing keys fail tests.
*   `http.py` provides HTTP transport and user agents.
*   `matching.py` compares legacy image signatures for the
    backfill scripts.
*   `media.py` caches downloads and extracts video frames. It
    also computes legacy signatures for the backfill scripts.
*   `migrate_storage.py` migrates legacy JSON records to SQLite.
*   `publisher.py` is the only wiki write path. It applies plans
    and refuses edit summaries that are not in
    `edit-summaries.yaml`.
*   `registry.py` loads and validates source definitions from
    `sources/`.
*   `runtime.py` polls registry sources through connectors into a
    caller-supplied sink. Connectors never see wiki or database
    handles.
*   `sigmatch.py` calls the Go scorer to compare media with
    wHash.
*   `storage.py` reads and writes pipeline records, post pools,
    match rows, and tracker checkpoints in SQLite, plus
    standalone JSON artifacts.
*   `wiki.py` provides MediaWiki queries and bot login.
*   `wikitext.py` parses and edits wikitext.

Service clients live in `connectors/`. The Go matcher lives in
`tools/sigmatch/`.
