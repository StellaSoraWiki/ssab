# ssab

ssab files official posts, news, videos, and stickers on a
MediaWiki wiki. It collects them from configured sources,
matches counterparts across languages, and publishes through a
bot account. Ambiguous items are reported for a human. Nothing
is guessed.

The shipped configuration is the SS deployment.

Commands plan by default. Nothing writes to the wiki until you
pass `--apply` or run an explicit apply command.

## Set up

You need:

*   A bot account with a bot password
*   Rights to edit, create pages, upload files, and move pages
*   The templates and categories your flags reference

Install:

*   Git LFS
*   [uv](https://docs.astral.sh/uv/)
*   [just](https://just.systems/)
*   Go
*   ffmpeg
*   curl

You don't need to know Python or Go. `uv` provisions Python.

```sh
git clone <repository-url> ssab
cd ssab
git lfs pull
just setup
cp .env.example .env
```

Fill in `.env` for the commands you run. `.env.example` is the
full list. Then check the source definitions:

```sh
just list-sources
just validate-sources
```

Run commands from the repository root. `just --list` shows
every task.

## Run it

| Task | Command |
| ---- | ------- |
| Ingest a fed raw dump | `uv run python -m pipelines.posts.tracker.grok_ingest FILE --apply` |
| File new posts and videos | `uv run python -m pipelines.posts.tracker.tracker_main --apply` |
| File news and banners | `just run pipelines.news.main run`, then `just run pipelines.news.main apply` |
| Audit and fix stickers | `uv run python -m pipelines.stickers.audit_fix.main --apply` |
| Upload a sticker pack | `uv run python -m pipelines.stickers.uploads.upload_main PACK --apply` |

Drop `--apply` to preview. The plan prints and nothing writes
to the wiki. Ingest writes only to local pools. The
`wiki_writes` switch in `flags/sources/posts.yaml` overrides
`--apply`.

Each pipeline README covers its entry point, exceptions, and
configuration. Backfills and one-off scripts are maintenance
tools. Read a one-off script before running it.

## Configure it

Edit data before code:

*   **`.env`**. Secrets and endpoints. Secrets never go in
    YAML.
*   **`sources/*.yaml`**. What gets polled. Toggle `enabled`.
*   **`flags/`**. Switches, thresholds, series, categories.
    Every key is commented. Bad keys fail tests.
*   **`core/edit-summaries.yaml`**. Every edit summary. The
    publisher refuses summaries not in this file.

Name fixes go in data files next to their pipeline, not code.

## Exceptions

Unmatched items, missing counterparts, and unexpected page
states are reported and skipped. Fix the data that caused the
exception and rerun. Plans, checkpoints, and reports live in
`data/`. See [data/README.md](data/README.md). Run one writer
per dataset at a time.

## Extend it

*   **New feed:** add a `sources/*.yaml` entry.
    `just add-source AREA KIND KEY` scaffolds it.
*   **New platform:** add a connector.
    `just add-connector KIND` scaffolds it.
*   **New workflow:** add a pipeline that emits a plan. Only
    the publisher writes to the wiki.

Details: [docs/adding-a-pipeline.md](docs/adding-a-pipeline.md).

## Contribute

```sh
just check
git lfs push --all origin
git push
```

Push LFS objects first. The remote rejects pushes that
reference objects it doesn't have. Style and commit rules are
in [AGENTS.md](AGENTS.md).

## Layout

*   **`connectors/`**. Source clients. Fetch and normalize
    only.
*   **`core/`**. Registry, runtime, contracts, publisher,
    storage.
*   **`pipelines/`**. Workflows. Each has a README.
*   **`sources/`**. What to poll.
*   **`flags/`**. How to behave.
*   **`data/`**. Databases, plans, reports (Git LFS).
*   **`tools/`**. Go media matcher, repository tooling.
*   **`docs/`**. Guides.
*   **`tests/`**. Tests.
*   **`one_shots/`**. Maintenance scripts.

## License

Project code is CC0-1.0 (SPDX headers). Vendored guides and
`data/` carry their own terms. Not affiliated with the game's
developer or publisher.
