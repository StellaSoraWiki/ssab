# ssab

ssab uses a bot account to add official posts, news,
videos, and stickers to a MediaWiki wiki. It links each
post to its counterpart in another language. Posts it
can't match confidently are reported, not changed.

Preview first: most commands show a plan, the
changes ssab wants to make. Nothing changes on the wiki
until you add `--apply`; exceptions are noted below.

[Set up](#set-up-ssab) · [Run updates](#run-updates) ·
[Settings](#change-settings) ·
[Problems](#fix-reported-problems) ·
[Extend](#add-a-feed-platform-or-pipeline) ·
[Contribute](#contribute) · [Repository map](#repository-map)
· [License](#license)

## Set up ssab

You need:

*   Bot account with a bot password.
*   Permission to edit, create, and move pages, and
    upload files.
*   Templates and categories named in settings under
    `flags/`.

Tools:

*   Git LFS
*   [uv](https://docs.astral.sh/uv/)
*   [just](https://just.systems/)
*   Go
*   ffmpeg
*   curl

No Python or Go knowledge needed; uv installs Python.

Run setup steps in order. Afterwards, run every
command from the repository root.

Placeholder: `<repository-url>` — address of your
copy of ssab.

Step 1 of 7. Download the repository.

```bash
git clone <repository-url> ssab
```

Step 2 of 7. Go into the repository.

```bash
cd ssab
```

Step 3 of 7. Download the large data files.

```bash
git lfs pull
```

Step 4 of 7. Install ssab and build its tools.

```bash
just setup
```

Step 5 of 7. Create your `.env` file.

```bash
cp .env.example .env
```

Step 6 of 7. Fill in `.env` for your commands; it
lists every option.

Step 7 of 7. Check your source definitions.

```bash
just validate-sources
```

## Run updates

One at a time: never run two commands on the same
data.

Preview: remove `--apply`. News exception: `run`
previews, `apply` writes.

### Stop all wiki writes

Turn off `wiki_writes` in `flags/sources/posts.yaml`.
It overrides `--apply` and news `apply`.

### Grok dump

Local only: `<file>` is the path from Grok.
Ingesting saves the dump locally; the wiki stays
unchanged.

Ingest the Grok dump.

```bash
uv run python -m pipelines.posts.tracker.grok_ingest <file> --apply
```

### Posts and videos

Add new posts and videos.

```bash
uv run python -m pipelines.posts.tracker.tracker_main --apply
```

### News and banners

Prepare the news and banner plan.

```bash
just run pipelines.news.main run
```

Create the planned news and banner pages.

```bash
just run pipelines.news.main apply
```

### Stickers

Fix sticker names, categories, and templates.

```bash
uv run python -m pipelines.stickers.audit_fix.main --apply
```

Placeholder: `<pack>` — number of the pack to
upload.

Upload the sticker pack.

```bash
uv run python -m pipelines.stickers.uploads.upload_main <pack> --apply
```

### Backfills and one-offs

Maintenance only: backfills fill in older posts;
each pipeline README lists its backfill commands.
Read each [one-off script](one_shots/README.md)
first.

## Change settings

Change data files before code. Name fixes go in data
files beside their pipeline.

*   `.env`. Secrets and endpoints. Never put
    secrets in YAML.
*   `sources/*.yaml`. Sources to check; `enabled`
    turns each on or off.
*   `flags/`. Thresholds, series, categories. Every
    key is commented; tests reject bad keys.
*   `core/edit-summaries.yaml`. Allowed summaries.
    Others won't be used.

## Fix reported problems

Skipped and reported:

*   Unmatched counterpart. Candidates exist, but
    none matches confidently.
*   Missing counterpart. No candidate found.
*   Unexpected page state. Left untouched.

Fix the data, then rerun. Plans and reports are in
`data/`; see [how ssab stores plans and
reports](data/README.md).

## Add a feed, platform, or pipeline

*   New feed, known platform. Source. Data only.
*   New platform. Connector. Reads that platform.
*   New wiki work. Pipeline. Prepares a plan; only
    the publisher writes to the wiki.

Read [adding a source, connector, or
pipeline](docs/adding-a-pipeline.md) first.

## Contribute

First, read [the style and commit
rules](AGENTS.md).

Step 1 of 3. Run the checks.

```bash
just check
```

Step 2 of 3. Upload the large files first.

```bash
git lfs push --all origin
```

Step 3 of 3. Upload your commits.

```bash
git push
```

## Repository map

*   `connectors/`. Read sources; return posts in
    one common shape.
*   `core/`. Loads settings, stores records, runs
    pipelines, publishes.
*   `pipelines/`. Post, news, video, and sticker
    plans. Each pipeline has a README.
*   `data/`. Databases, plans, reports. Git LFS
    tracks large files.
*   `tools/`. Go image matcher, repository helpers.

## License

CC0-1.0 for project code (SPDX header per file);
vendored guides and `data/` keep separate terms.
