# Add a source, connector, or pipeline

Most new work needs no new code. Take the cheapest rung that
fits, and stop there.

## 1. Add a source (data only)

A new feed of an existing kind is a YAML entry. Scaffold it,
fill it in, and validate:

```sh
just add-source AREA KIND KEY
just validate-sources
just list-sources
```

Sources live in `sources/<area>.yaml`. A definition names its
kind, whether it is enabled, and source-specific fields such as
account, language, query, and poll interval. Endpoints reference
environment variables with `${NAME}` syntax. Secrets, operator
identity, and local paths stay in `.env`. YAML never contains
credentials. See the [source registry design](source-registry.md)
for the field list.

Behaviour knobs go in `flags/`, which mirrors the code tree:
`flags/connectors/`, `flags/core/`, and `flags/sources/`. Every
key is commented in its file, and the schema in
`core/flags_schema.py` rejects unknown, mistyped, or missing
keys. A new knob needs a schema entry and a comment.

## 2. Add a connector (small adapter)

A new platform or protocol needs one adapter module:

```sh
just add-connector KIND
```

The generator scaffolds the connector, its contract test, and
its flags file, and refuses to overwrite existing files. A
connector polls one source and returns normalized records. The
runtime wraps them in `RawRecord` values at the boundary (see
`core/contracts.py`). A connector never touches the wiki or the
database. It receives no wiki or database handles, by
construction.

## 3. Add a pipeline (new wiki surface)

A pipeline turns stored records into wiki edits. Copy the shape
of an existing pipeline, such as `pipelines/news/` or
`pipelines/videos/`:

1.  Create `pipelines/<area>/` with a `main.py` composition root
    that wires connectors, parsing, matching, and planning
    together. Keep stages pure where you can: parsers produce
    `DomainRecord` values, and generators produce a `Plan`.
2.  Emit plan items only. The publisher in `core/publisher.py`
    is the only wiki write path. A pipeline never writes to the
    wiki directly.
3.  Add an edit summary key for each new write type in
    `core/edit-summaries.yaml`, and reference summaries by key.
    The publisher refuses a summary that is not in that file, so
    invented summaries are impossible by construction.
4.  Plan by default. Use `core.cli.apply_parser` so the entry
    point writes only with `--apply`, `--help` is safe, and
    unknown arguments are errors. Respect the `wiki_writes`
    kill switch where the pipeline has one.
5.  Report exceptions instead of guessing. Unmatched or
    ambiguous items go to a human with enough context to decide.
    Name fixes and overrides belong in data files next to the
    pipeline, never in code.
6.  Add flags under `flags/sources/` with a schema entry, and
    sources under `sources/` if the pipeline polls anything.
7.  Register the entry point in the allowlist in
    `tests/test_architecture.py`. The architecture tests enforce
    the layering: connectors import no wiki or pipeline code,
    core imports no pipelines, and only the publisher writes.
8.  Write the pipeline README with the standard skeleton: what
    it files, how to run it and when it writes, its exceptions,
    and its configuration.
9.  Add tests with offline fixtures, then run `just check`.

## 4. Change the core (rare)

Storage, the publisher, the runtime, and the contracts are the
framework. Change them only when a workflow cannot fit the
rungs above. The architecture tests are the guardrails. A core
change that needs a test weakened needs a design discussion
first.

## Fork checklist

A fork keeps the core and replaces the deployment data:

*   Replace `sources/` with your feeds, or disable the shipped
    sources.
*   Replace `flags/sources/` values (series, sections,
    categories, languages) with your wiki's.
*   Delete `data/` and re-backfill. The shipped databases are
    production state for the reference deployment, not a
    starting point.
*   Replace pipeline data files such as aliases and overrides,
    and delete pipelines your wiki does not need.
*   Set your wiki, bot account, and endpoints in `.env`. See
    `.env.example`.
