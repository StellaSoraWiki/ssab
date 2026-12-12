# Add a source, connector, or pipeline

*   **New feed**. Add a source. Data only.
*   **New platform**. Add a connector. One adapter module.
*   **New workflow**. Add a pipeline. It emits a plan.

## Source

```bash
just add-source AREA KIND KEY
just validate-sources
```

*   **Location**. `sources/<area>.yaml`.
*   **Fields**. Kind, `enabled`, account, language, query,
    poll interval.
*   **Endpoints**. `${NAME}` environment references.
*   **Secrets**. `.env` only, never YAML.
*   **Knobs**. `flags/`, mirroring the code tree. Comment
    every key. Add a schema entry in `core/flags_schema.py`.
    Bad keys fail tests.

See [source-registry.md](source-registry.md).

## Connector

```bash
just add-connector KIND
```

Scaffolds the connector, its contract test, and its flags
file. A connector polls one source and returns normalized
records. It never touches the wiki or the database.

## Pipeline

Copy the shape of `pipelines/news/` or `pipelines/videos/`.

Build it:

1.  Add `pipelines/<area>/` with a `main.py` entry point.
2.  Emit a `Plan` (see `core/contracts.py`). Only the
    publisher writes to the wiki.
3.  Add edit summary keys to `core/edit-summaries.yaml`.
4.  Plan by default. Use `core.cli.apply_parser`.
5.  Report exceptions. Never guess. Name fixes go in data
    files, not code.

Register it:

1.  Add flags and sources as needed, with schema entries.
2.  Register the entry point in `tests/test_architecture.py`.
3.  Write the README: what it files, how to run it,
    exceptions, configuration.
4.  Add offline tests. Run `just check`.

## Core

Rarely changed. The architecture tests enforce the layering:
connectors import no wiki or pipeline code, core imports no
pipelines, only the publisher writes.
