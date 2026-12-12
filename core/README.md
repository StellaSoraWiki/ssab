# Core modules

Internal reference. Pipelines and connectors depend on core,
never the reverse (`tests/test_architecture.py`).

## Wiki writes

*   `publisher.py`. Only wiki writer. Refuses
    summaries unlisted in `edit-summaries.yaml`.
*   `contracts.py`. Shared record format and `Plan` for
    wiki-change requests.
*   `cli.py`. Shared `--apply` option. Without it,
    plan only, no wiki writes.
*   `runtime.py`. Polls enabled sources through
    connectors and returns posts.
*   `registry.py`. Loads and checks `sources/`. See
    [source definitions](../docs/source-registry.md).

## Shared services

*   `config.py`. Loads `.env` values and `flags/`
    settings.
*   `flags_schema.py`. Checks settings. Unknown or
    malformed keys fail tests.
*   `storage.py`. SQLite records, posts, and progress.
    Schema here. See [data](../data/README.md).
*   `wiki.py`. Queries and bot login.
*   `wikitext.py`. Reads and edits wikitext.
*   `sigmatch.py`. Scores from Go matcher. See
    [sigmatch](../tools/sigmatch/README.md).
*   `http.py`. HTTP with ssab user agents.

## Legacy modules

Don't delete or build new work on them.
Backfills and the tracker use them.

*   `media.py`. Downloads, video frames, and older
    signatures.
*   `matching.py`. Older signature comparison.
*   `migrate_storage.py`. Migration only. Imports
    old JSON. See
    [migration](../data/README.md#migrate-a-data-directory).
