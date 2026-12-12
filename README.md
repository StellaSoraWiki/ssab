# ssab

ssab is a framework for filing official media on a MediaWiki
wiki. It collects posts, news, videos, and stickers from
configured sources, matches counterparts across languages, and
files them on the wiki through a bot account. Humans handle the
exceptions it reports.

The shipped sources, flags, data, and pipelines are the SS
reference deployment. The core (source registry, runtime,
contracts, publisher, and media matcher) is generic. Fork it,
replace the deployment data, and add pipelines for your wiki.
See [Add a source, connector, or pipeline](docs/adding-a-pipeline.md).

## How a run works

Every workflow follows the same shape:

1.  **Collect.** Connectors poll configured sources into local
    pools and databases.
2.  **Match.** Counterparts across languages are matched by
    rules and media signatures. One language anchors each item.
    The others corroborate.
3.  **Plan.** The pipeline builds a plan of uploads, page
    edits, moves, and creations, and prints it.
4.  **Publish.** Only the publisher writes to the wiki, and only
    with edit summaries from `core/edit-summaries.yaml`.
5.  **Report.** Unmatched or ambiguous items become exceptions
    for a human. The framework never guesses.

Entry points plan by default. Nothing writes to the wiki until
you pass `--apply` or run an explicit apply command. `--help`
is always safe, and an unknown argument is an error.

## Choose your path

| You want to | You need | Start here |
| ----------- | -------- | ---------- |
| Run the workflows | No Python or Go skills | [Set up](#set-up), then [Run the routine workflows](#run-the-routine-workflows) |
| Change what gets filed | YAML editing | [Configure without code](#configure-without-code) |
| Add a feed or workflow | Some Python | [Extend or fork it](#extend-or-fork-it) |
| Run it on another wiki | Some Python | [Extend or fork it](#extend-or-fork-it) |

## Set up

Before you start, prepare the wiki side:

*   A MediaWiki site and its API endpoint.
*   A bot account with a bot password. The account needs rights
    to edit, create pages, upload files, and move pages.
*   The templates and categories your flags reference. Pipelines
    create some category pages, but they do not invent your
    wiki's structure.

Then install the tools. You need Git with Git LFS,
[uv](https://docs.astral.sh/uv/) for Python,
[just](https://just.systems/) for tasks, Go to build the media
matcher, and ffmpeg and curl. You do not need to know Python or
Go to run the workflows. `uv` provisions Python for you.

1.  Clone the repository and pull the Git LFS files.

    ```sh
    git clone <repository-url> ssab
    cd ssab
    git lfs pull
    ```

2.  Install dependencies and build the media matcher.

    ```sh
    just setup
    ```

3.  Copy the configuration template and fill in the settings
    for the commands you run. `.env.example` is the
    authoritative list. It groups wiki credentials, source
    accounts and endpoints, and optional path overrides.

    ```sh
    cp .env.example .env
    ```

4.  Check the setup. List the registered sources and validate
    their definitions.

    ```sh
    just list-sources
    just validate-sources
    ```

Run commands from the repository root. Run `just --list` to see
every task. Each pipeline README names its entry point, when it
writes, its exceptions, and its configuration.

## Run the routine workflows

| Task | Command | Writes to the wiki |
| ---- | ------- | ------------------ |
| Ingest a fed raw dump | `uv run python -m pipelines.posts.tracker.grok_ingest FILE --apply` | Never. Local pools only |
| File new posts and videos | `uv run python -m pipelines.posts.tracker.tracker_main --apply` | With `--apply` |
| File news and banners | `just run pipelines.news.main run`, then `just run pipelines.news.main apply` | The `apply` command |
| Audit and fix stickers | `uv run python -m pipelines.stickers.audit_fix.main --apply` | With `--apply` |
| Upload a sticker pack | `uv run python -m pipelines.stickers.uploads.upload_main PACK --apply` | With `--apply` |

Run any of these without `--apply` first. The plan prints what
would happen and writes nothing to the wiki. Review it, then
rerun with `--apply`. The `wiki_writes` switch in
`flags/sources/posts.yaml` overrides `--apply` as a kill switch.

Backfill pipelines, standalone video commands, and one-off
scripts are maintenance tools, not routine filing. Their
READMEs say when to run them. Read a one-off script before you
run it. See [one-off scripts](one_shots/README.md).

## Configure without code

Four data surfaces control behaviour. Edit these before you
edit code:

*   `.env` holds secrets and endpoints: wiki credentials,
    source accounts, and local paths. Copy `.env.example` and
    fill in only what your commands need. Secrets never go in
    YAML.
*   `sources/*.yaml` defines what gets polled, per workflow
    area. Enable or disable a source with its `enabled` field.
    Validate with `just validate-sources`.
*   `flags/` holds switches, thresholds, series, sections, and
    categories. It mirrors the code tree, and every key is
    commented in its file. Unknown or mistyped keys fail tests.
*   `core/edit-summaries.yaml` holds every edit summary, keyed
    by write type. The publisher refuses a summary that is not
    in this file.

Name fixes and overrides for a pipeline live in data files next
to that pipeline. Add new mismatches there, never in code.

## When something needs a human

Exceptions are the normal output of a careful run, not a
failure. A post with no counterpart, a banner with no anchor
announcement, a video that matches no page, or a file in an
unexpected state is reported and skipped. Nothing is guessed
and nothing unexpected is overwritten.

Decide each exception, fix the data that caused it (a source
definition, a flag, an alias, or an edit summary), and rerun.
Plans, checkpoints, pools, and run reports live in `data/`.
See the [pipeline data documentation](data/README.md) for what
owns each file. Run one writer per dataset at a time.

## Extend or fork it

Take the cheapest rung that fits:

1.  **Data only.** A new feed, series, or language is a
    `sources/*.yaml` entry plus flags and an edit summary. No
    code. Scaffold with `just add-source AREA KIND KEY`.
2.  **Small adapter.** A new platform or protocol is one
    connector that returns normalized records and never touches
    the wiki. Scaffold with `just add-connector KIND`.
3.  **New pipeline.** A new wiki surface is a
    `pipelines/<area>/` package that emits a plan for the
    publisher, with the standard README skeleton.
4.  **Core change.** Storage, publisher, runtime, and contracts
    change rarely, behind the architecture tests.

A fork keeps the core and replaces the deployment data:
sources, source flags, pipeline data files, and `.env`. Delete
`data/` and re-backfill. The shipped databases are production
state for the reference deployment, not a starting point. The
full recipe and fork checklist are in
[Add a source, connector, or pipeline](docs/adding-a-pipeline.md).

## Contribute

Run the full check before you commit. It compiles the Python
modules, runs the tests, and builds the Go tools:

```sh
just check
```

Style, commit, and layering rules live in
[AGENTS.md](AGENTS.md). Documentation follows the Google
Markdown style guide for mechanics and the Microsoft Writing
Style Guide for prose. Keep documentation evergreen: name
conventions and discovery commands instead of listing volatile
details.

Before you push, upload the Git LFS objects first. The remote
rejects a push that references LFS objects it does not have:

```sh
git lfs push --all origin
git push
```

## Repository map

| Path | Role |
| ---- | ---- |
| `connectors/` | Source clients. They fetch and normalize. They never write to the wiki |
| `core/` | The framework: registry, runtime, contracts, publisher, storage |
| `pipelines/` | Workflows that turn stored records into plans. Each has a README |
| `sources/` | Source definitions, split by workflow area |
| `flags/` | Switches and behaviour knobs, mirroring the code tree |
| `data/` | Pipeline databases, plans, checkpoints, and archives (Git LFS) |
| `tools/` | The Go media matcher and repository tooling |
| `docs/` | Design and extension guides |
| `one_shots/` | Standalone maintenance scripts. Read before running |
| `tests/` | Unit, contract, schema, and architecture tests |

## License

Code written for this project is CC0-1.0, marked with SPDX
headers in each file. Vendored style guides and the contents of
`data/` carry their own terms and are not covered by that
dedication. This project is not affiliated with the game's
developer or publisher.

## See also

*   [Add a source, connector, or pipeline](docs/adding-a-pipeline.md)
*   [Source registry design](docs/source-registry.md)
*   [Pipeline data documentation](data/README.md)
*   [Media matcher documentation](tools/sigmatch/README.md)
*   [Core framework](core/README.md)
