# Core modules

This is internal reference for developers. It tells you
which core module owns what, so you change the right file
and don't duplicate what ssab already does. Pipelines and
connectors depend on core. Core depends on neither, and the
architecture tests keep it that way.

## Modules that decide what reaches the wiki

*   **`publisher.py`**. The only module that writes to the
    wiki. It refuses any edit summary that isn't listed in
    `edit-summaries.yaml`.
*   **`contracts.py`**. The shared record format and the
    `Plan` type pipelines return to ask for wiki changes.
*   **`cli.py`**. The shared `--apply` option. Without it, a
    command shows what it would change and writes nothing to
    the wiki.
*   **`runtime.py`**. Polls each enabled source through its
    connector and hands the posts to the caller.
*   **`registry.py`**. Loads and checks the source
    definitions in `sources/`.

## Modules everything else builds on

*   **`config.py`**. Loads your `.env` values and the
    settings in `flags/`.
*   **`flags_schema.py`**. Checks those settings. An unknown
    or malformed key fails the tests.
*   **`storage.py`**. Stores records, post collections, and
    saved progress in SQLite.
*   **`wiki.py`**. Asks the wiki questions and logs the bot
    in.
*   **`wikitext.py`**. Reads and edits wikitext.
*   **`sigmatch.py`**. Asks the Go image matcher how similar
    two images are.
*   **`http.py`**. Makes HTTP requests with ssab's user
    agents.

## Older modules still in use

These predate the current design. Backfills and the tracker
still use them, so don't delete them, but don't build new
work on them either.

*   **`media.py`**. Downloads media, extracts video frames,
    and computes the older image signatures.
*   **`matching.py`**. Compares those older signatures.
*   **`migrate_storage.py`**. Imports records from the older
    JSON files into SQLite. You run it when you move a data
    directory to the current format, not as part of daily
    work.
