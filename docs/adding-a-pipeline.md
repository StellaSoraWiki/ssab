# Add a source, connector, or pipeline

This page is for you if you want ssab to cover something new.
Start with the smallest change that does the job:

*   **A new feed on a platform ssab already reads.** Add a
    source; you'll edit data files only, with no code to
    write.
*   **A new platform.** Add a connector, the module that
    reads one platform and hands its posts to ssab.
*   **A new kind of wiki work.** Add a pipeline, the
    workflow that decides what changes on the wiki.

A source says what to read. A connector knows how to read
it. A pipeline decides what to do with the posts.

## Add a source

Create a starter entry in `sources/<area>.yaml`. Replace
`<area>` with the workflow area (`posts`, `news`, or
`videos`), `<kind>` with the connector that will read the new source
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

*   **Secrets stay in `.env`.** Put each secret there, and
    refer to it in YAML as `${NAME}`. The same goes for
    endpoints and accounts.
*   **Settings live in `flags/`.** The folder mirrors the
    code tree. Comment every key you add, and add a matching
    entry to the schema in `core/flags_schema.py`. If you
    skip the schema entry, the tests fail on the unknown
    key.

For the full list of fields, read
[how source definitions work](source-registry.md).

## Add a connector

Create the starter files for a connector. Replace `<kind>`
with the name sources will use to select it (for example,
`bilibili_feed`).

```bash
just add-connector <kind>
```

The command creates the connector module, a contract test,
and a settings file in `flags/`. Your connector polls one
source and returns the posts in the shared record format,
the one shape every pipeline understands. It doesn't touch
the wiki or the database. Connectors only read, so a broken
one can't change either.

## Add a pipeline

Copy `pipelines/news/` or `pipelines/videos/` and adapt it.
Each one already has the shape ssab expects.

Build your pipeline in five steps.

1.  Create `pipelines/<area>/` with a `main.py` file you can
    run.
2.  Return a `Plan`, the list of changes you're asking for
    (see `core/contracts.py`). Only the publisher, ssab's
    one wiki-writing module, writes those changes to the
    wiki.
3.  Add your edit summaries to `core/edit-summaries.yaml`.
    The publisher refuses to use a summary unless it's
    listed there.
4.  Add the `--apply` option with `core.cli.apply_parser`.
    Without `--apply`, your pipeline shows its plan and
    writes nothing.
5.  Report anything ambiguous as a problem for a person to
    sort out, instead of guessing. Put name fixes in data
    files next to your pipeline, not in code.

Then register your pipeline.

1.  Add any settings and sources it needs, and schema
    entries for the settings.
2.  Register its entry point in
    `tests/test_architecture.py`.
3.  Write a README that explains what it files, how to run
    it, what problems it reports, and which settings it
    uses.
4.  Add offline tests that use saved example data.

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
