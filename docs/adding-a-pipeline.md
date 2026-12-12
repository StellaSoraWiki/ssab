# Add a source, connector, or pipeline

*   **New feed**. Add a source. Data only.
*   **New platform**. Add a connector. One adapter module.
*   **New workflow**. Add a pipeline. It works out the edits
    first, then applies them.

## Source

Create the starter entry for a new source:

```bash
just add-source AREA KIND KEY
```

Check that every source definition is valid:

```bash
just validate-sources
```

*   **Location**. `sources/<area>.yaml`.
*   **Fields**. Kind, `enabled`, account, language, query,
    poll interval.
*   **Endpoints**. `${NAME}` environment references.
*   **Secrets**. `.env` only, never YAML.
*   **Settings**. `flags/`, mirroring the code tree. Comment
    every key. Add a schema entry in `core/flags_schema.py`.
    Bad keys fail tests.

See [source-registry.md](source-registry.md).

## Connector

Create the starter files for a new connector:

```bash
just add-connector KIND
```

This creates the connector, its contract test, and its flags
file. A connector polls one source and returns records in the
common shape. It never touches the wiki or the database.

## Pipeline

Copy the shape of `pipelines/news/` or `pipelines/videos/`.

Build it:

1.  Add `pipelines/<area>/` with a `main.py` file to run.
2.  Return a `Plan` (see `core/contracts.py`). Only the
    publisher writes to the wiki.
3.  Add edit summary keys to `core/edit-summaries.yaml`.
4.  Without `--apply`, show what would change and write
    nothing to the wiki. Use `core.cli.apply_parser` to add
    that option.
5.  Report anything ambiguous instead of guessing. Name
    fixes go in data files, not code.

Register it:

1.  Add flags and sources as needed, with schema entries.
2.  Register the entry point in `tests/test_architecture.py`.
3.  Write the README: what it files, how to run it, what it
    reports, and how to configure it.
4.  Add offline tests.

Run every check before you finish:

```bash
just check
```

## Core

Rarely changed. The architecture tests enforce the layering:
connectors import no wiki or pipeline code, core imports no
pipelines, only the publisher writes.
