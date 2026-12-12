# Add a source, connector, or pipeline

Start with the smallest change that does the job:

*   Source. Data only for a new feed on a known
    platform.
*   Connector. Code that reads a new platform.
*   Pipeline. Logic that decides what changes on
    the wiki.

## Add a source

*   `<area>`. Must be `posts`, `news`, or `videos`,
    in `sources/<area>.yaml`.
*   `<kind>`. Connector that reads it, such as
    `pacchi_search`.
*   `<key>`. Short source name, such as
    `odyssey_en`.

Step 1 of 3. Create the starter source entry.

```bash
just add-source <area> <kind> <key>
```

Step 2 of 3. Fill in account, language, and query in
the source definition.

Step 3 of 3. Validate every source definition.

```bash
just validate-sources
```

*   `.env`. Secrets, endpoints, and accounts go
    here only. Reference them in YAML as `${NAME}`.
*   `flags/`. Put settings here in files that
    mirror the code tree. Comment every key and add a
    schema entry in
    [`core/flags_schema.py`](../core/flags_schema.py).
    Tests fail on unknown keys.

See [source definition fields](source-registry.md).

## Add a connector

Placeholder: `<kind>` — name sources use to select
it, e.g. `bilibili_feed`.

Create the starter connector files.

```bash
just add-connector <kind>
```

*   Generated files. You get a connector module, a
    contract test, and a settings file in `flags/`.
*   Connector duties. Poll one source and return
    posts in the shared record format every pipeline
    understands.
*   Safety rule. Never touch the wiki or
    database. Connectors only read, so a broken
    connector changes neither.

## Add a pipeline

Copy [`pipelines/news/`](../pipelines/news/) or
[`pipelines/videos/`](../pipelines/videos/) and adapt
it; either has the right shape.

### Build the pipeline

*   Plan. Create `pipelines/<area>/` with a
    runnable `main.py`. Return a `Plan` listing
    requested changes (see
    [`core/contracts.py`](../core/contracts.py)). Only
    the publisher writes to the wiki.
*   Edit summaries. Add yours to
    [`core/edit-summaries.yaml`](../core/edit-summaries.yaml);
    the publisher refuses others.
*   `--apply`. Add via `core.cli.apply_parser` (see
    [`core/cli.py`](../core/cli.py)). Without it, show
    the plan and write nothing.
*   Problems. Report ambiguous cases for a person.
    Never guess.
*   Name fixes. Put them in data files beside your
    pipeline, not in code.

### Register the pipeline

*   Settings and sources. Add any you need, with
    schema entries for settings.
*   Architecture test. Register the entry point in
    [`tests/test_architecture.py`](../tests/test_architecture.py).
*   README. Cover what it files, how to run it,
    problems reported, and settings used.
*   Offline tests. Use saved example data.

Run every check.

```bash
just check
```

## Core: change only when you must

Core changes are rarely needed. Architecture tests
enforce these boundaries:

*   Connectors import no wiki or pipeline code.
*   Core imports no pipelines.
*   Only the publisher writes to the wiki.

Fighting these rules? Put it in a pipeline.
