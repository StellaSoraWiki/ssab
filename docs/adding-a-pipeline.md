# Add a source, connector, or pipeline

This page is for you if you want ssab to cover something new.
Start with the smallest change that does the job:

*   **A new feed on a platform ssab already reads.** Add a
    source. You'll edit data files only, no code.
*   **A new platform.** Add a connector, the module that
    reads one platform and hands ssab its posts.
*   **A new kind of wiki work.** Add a pipeline, the workflow
    that decides what changes on the wiki.

A source says what to read. A connector knows how to read
it. A pipeline decides what to do with what it read.

## Add a source

Create a starter entry in `sources/<area>.yaml`. Replace
`<area>` with the workflow area (`posts`, `news`, or
`videos`), `<kind>` with the connector that will read it
(for example, `pacchi_search`), and `<key>` with a short
name for this source (for example, `odyssey_en`).

```bash
just add-source <area> <kind> <key>
```

Open the entry the command created and fill in the account,
language, and query. Then check that every source definition
is valid.

```bash
just validate-sources
```

A few rules keep sources easy to change later:

*   **Secrets stay in `.env`.** In YAML, refer to an endpoint
    or account with `${NAME}` and put the real value in
    `.env`. Never put a credential in YAML.
*   **Settings live in `flags/`.** The folder mirrors the
    code tree. Comment every key you add, and add a matching
    entry to the schema in `core/flags_schema.py`, or the
    tests will fail on the unknown key.

For the full list of fields, read
[how source definitions work](source-registry.md).

## Add a connector

Create the starter files for a connector. Replace `<kind>`
with the name sources will use for it (for example,
`bilibili_feed`).

```bash
just add-connector <kind>
```

The command creates the connector module, its contract test,
and its settings file in `flags/`. Your connector polls one
source and returns its posts in the shared record format,
the one shape every pipeline understands. It doesn't touch
the wiki or the database. That's deliberate: connectors only
read, so a broken connector can't damage anything.

## Add a pipeline

Copy `pipelines/news/` or `pipelines/videos/` and adapt it.
They already have the shape ssab expects.

Build your pipeline:

1.  Create `pipelines/<area>/` with a `main.py` file you can
    run.
2.  Return a `Plan`, the list of changes you want made (see
    `core/contracts.py`). Only the publisher, ssab's one
    wiki-writing module, puts changes on the wiki.
3.  Add your edit summaries to `core/edit-summaries.yaml`.
    The publisher refuses any summary that isn't listed
    there.
4.  Make `--apply` the switch that changes the wiki. Without
    it, your pipeline shows what it would change and writes
    nothing. Use `core.cli.apply_parser` to add the option.
5.  Report anything ambiguous as a problem for a person to
    sort out. Don't guess. Put name fixes in data files next
    to your pipeline, not in code.

Register your pipeline:

1.  Add the settings and sources it needs, with schema
    entries for the new settings.
2.  Register its entry point in
    `tests/test_architecture.py`.
3.  Write its README: what it files, how you run it, what it
    reports, and how you configure it.
4.  Add tests that run offline, with saved example data.

Run every check before you finish.

```bash
just check
```

## Change core only when you must

You'll rarely need to. Core is the shared foundation, and
the architecture tests enforce how the pieces fit together:
connectors import no wiki or pipeline code, core imports no
pipelines, and only the publisher writes to the wiki. If
your change fights those rules, it probably belongs in a
pipeline instead.
