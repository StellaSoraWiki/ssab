# Core modules

This page is an internal reference for developers. It tells
you what each core module does, so you change the right
file instead of duplicating code ssab already has. Pipelines and
connectors depend on core. Core depends on neither, and the
architecture tests keep it that way.

## Modules that decide what reaches the wiki

*   **`publisher.py`** is the only module that writes to the
    wiki. It refuses to use an edit summary unless the
    summary is listed in `edit-summaries.yaml`.
*   **`contracts.py`** defines the shared record format and
    the `Plan` type pipelines return when they ask for wiki
    changes.
*   **`cli.py`** provides the shared `--apply` option.
    Without `--apply`, a command shows its plan and writes
    nothing to the wiki.
*   **`runtime.py`** polls each enabled source through its
    connector and hands the posts back to its caller.
*   **`registry.py`** loads and checks the source
    definitions in `sources/`.

## Modules everything else builds on

*   **`config.py`** loads values from `.env` and settings
    from `flags/`.
*   **`flags_schema.py`** checks those settings. An unknown
    or malformed key makes the tests fail.
*   **`storage.py`** keeps records, posts, and saved progress
    in SQLite.
*   **`wiki.py`** queries the wiki and logs the bot in.
*   **`wikitext.py`** reads and edits wikitext.
*   **`sigmatch.py`** asks the Go image matcher how similar
    two images are.
*   **`http.py`** makes HTTP requests with ssab's user
    agents.

## Older modules still in use

These modules predate the current design. Backfills and the
tracker still use them, so don't delete them. Don't build
new work on them either.

*   **`media.py`** downloads files, extracts video frames,
    and computes the older image signatures.
*   **`matching.py`** compares those older signatures.
*   **`migrate_storage.py`** imports records from the older
    JSON files into SQLite. Run it only when you move a data
    directory to the current format, not as part of daily
    work.
