# Add a source, connector, or pipeline

Take the cheapest rung that fits. No support is provided.

## New source (data only)

```sh
just add-source AREA KIND KEY
just validate-sources
```

Sources live in `sources/<area>.yaml`: kind, `enabled`, and
fields such as account, language, query, and poll interval.
Endpoints use `${NAME}` environment references. Secrets stay in
`.env`, never in YAML. See
[source-registry.md](source-registry.md).

Knobs go in `flags/`, mirroring the code tree. Comment every
key. Add a schema entry in `core/flags_schema.py`. Bad keys
fail tests.

## New connector (adapter)

```sh
just add-connector KIND
```

This scaffolds the connector, its contract test, and its flags
file. A connector polls one source and returns normalized
records. It never touches the wiki or the database.

## New pipeline (workflow)

Copy the shape of `pipelines/news/` or `pipelines/videos/`:

1.  Add `pipelines/<area>/` with a `main.py` composition root.
2.  Emit a `Plan` (see `core/contracts.py`). Only the publisher
    writes to the wiki.
3.  Add edit summary keys to `core/edit-summaries.yaml`.
    Reference summaries by key.
4.  Plan by default. Use `core.cli.apply_parser`. Write only
    with `--apply`. Respect the `wiki_writes` kill switch.
5.  Report exceptions. Never guess. Put name fixes in data
    files, not code.
6.  Add flags and sources as needed, with schema entries.
7.  Register the entry point in `tests/test_architecture.py`.
8.  Write the README: what it files, how to run it, exceptions,
    configuration.
9.  Add offline tests. Run `just check`.

## Core changes

Rare. Storage, publisher, runtime, and contracts are the
framework. The architecture tests enforce the layering:
connectors import no wiki or pipeline code, core imports no
pipelines, only the publisher writes.
