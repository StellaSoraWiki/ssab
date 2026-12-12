# ssab

ssab files official posts, news, videos, and stickers on a
MediaWiki wiki. It matches counterparts across languages and
publishes through a bot account. Ambiguous items are reported
for a human. Nothing is guessed.

Nothing changes on the wiki until you add `--apply` to a
command, or run a command that says it puts changes on the
wiki. Leave `--apply` out to see what a command would change
first.

## Set up ssab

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

You don't need to know Python or Go. `uv` installs Python for
you.

Run these in order. After setup, run every command from the
repository root.

Download the repository:

```bash
git clone <repository-url> ssab
```

Go into the repository:

```bash
cd ssab
```

Download the large data files:

```bash
git lfs pull
```

Install ssab and build its tools:

```bash
just setup
```

Create your settings file:

```bash
cp .env.example .env
```

Fill in `.env` for the commands you run. `.env.example` is the
full list.

See what ssab is set up to fetch:

```bash
just list-sources
```

Check those settings for mistakes:

```bash
just validate-sources
```

See every available task:

```bash
just --list
```

## Run workflows

Ingest a dump of data from Grok:

```bash
uv run python -m pipelines.posts.tracker.grok_ingest FILE --apply
```

This only saves the dump on this computer. It doesn't change
the wiki.

File new posts and videos on the wiki:

```bash
uv run python -m pipelines.posts.tracker.tracker_main --apply
```

Work out what news and banner pages to create:

```bash
just run pipelines.news.main run
```

Put those news and banner pages on the wiki:

```bash
just run pipelines.news.main apply
```

Fix sticker names, categories, and templates on the wiki:

```bash
uv run python -m pipelines.stickers.audit_fix.main --apply
```

Upload a sticker pack to the wiki:

```bash
uv run python -m pipelines.stickers.uploads.upload_main PACK --apply
```

If `wiki_writes` in `flags/sources/posts.yaml` is off, nothing
changes on the wiki, even with `--apply`.

Each pipeline README covers its exceptions and configuration.
Backfills and one-off scripts are maintenance tools. Read a
one-off script before running it.

## Configure sources

Edit data before code:

*   **`.env`**. Secrets and endpoints. Secrets never go in
    YAML.
*   **`sources/*.yaml`**. What gets fetched. Turn each source
    on or off with `enabled`.
*   **`flags/`**. Switches, thresholds, series, categories.
    Every key is commented. Bad keys fail tests.
*   **`core/edit-summaries.yaml`**. Every edit summary. The
    bot won't use a summary that isn't in this file.

Name fixes go in data files next to their pipeline, not code.

## Handle exceptions

Run one writer per dataset at a time.

These are reported and skipped, never guessed or overwritten:

*   Unmatched items
*   Missing counterparts
*   Unexpected page states

Fix the data that caused the exception and run the command
again. Working files and reports live in `data/`. See
[data/README.md](data/README.md).

## Extend pipelines

Add a new feed by adding a `sources/*.yaml` entry. This
creates the starting entry for you:

```bash
just add-source AREA KIND KEY
```

Add a new platform by adding a connector. This creates the
starting files for you:

```bash
just add-connector KIND
```

For a new workflow, add a pipeline. It works out the changes
first, and only the publisher puts them on the wiki.

Details: [docs/adding-a-pipeline.md](docs/adding-a-pipeline.md).

## Contribute

Run the checks:

```bash
just check
```

Upload the large data files first:

```bash
git lfs push --all origin
```

Then upload your commits:

```bash
git push
```

Style and commit rules are in [AGENTS.md](AGENTS.md).

## Repository layout

*   **`connectors/`**. Source clients. Fetch and normalize
    only.
*   **`core/`**. Registry, runtime, contracts, publisher,
    storage.
*   **`pipelines/`**. Workflows. Each has a README.
*   **`data/`**. Databases, plans, reports (Git LFS).
*   **`tools/`**. Go media matcher, repository tooling.

## License

Project code is CC0-1.0 (SPDX headers). Vendored guides and
`data/` carry their own terms.
