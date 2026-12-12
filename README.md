# ssab

ssab adds official posts, news, videos, and stickers to a
MediaWiki wiki through a bot account. ssab also finds each
post's counterpart, the same post in another language, and
links the versions together. When ssab can't match a post
with confidence, ssab reports the problem and leaves the wiki
alone so you can decide.

Most commands prepare a plan, the list of changes ssab wants
to make, and show you the plan first. Add `--apply` when
you're ready for ssab to change the wiki. Leave `--apply`
out while you're still checking the plan.

## Set up ssab

Before you start, make sure you have:

*   A bot account with a bot password
*   Permission to edit pages, create pages, upload files, and
    move pages
*   The templates and categories named in your settings, the
    files in `flags/`

Install these tools on your computer:

*   Git LFS
*   uv
*   just
*   Go
*   ffmpeg
*   curl

You can download [uv](https://docs.astral.sh/uv/) and
[just](https://just.systems/) from their websites. You don't
need to know Python or Go, because uv installs Python for
you.

Run the setup steps in order. After setup, run every command
from the repository root. In step 1, replace
`<repository-url>` with the address of your copy of ssab.

Step 1 of 8. Download the repository.

```bash
git clone <repository-url> ssab
```

Step 2 of 8. Go into the repository.

```bash
cd ssab
```

Step 3 of 8. Download the large data files.

```bash
git lfs pull
```

Step 4 of 8. Install ssab and build the tools ssab needs.

```bash
just setup
```

Step 5 of 8. Create your `.env` file.

```bash
cp .env.example .env
```

Step 6 of 8. Fill in `.env` for the commands you plan to
run. You'll find every option listed in `.env.example`.

A source is an account or feed ssab checks for new posts.

Step 7 of 8. See the sources ssab checks.

```bash
just list-sources
```

Step 8 of 8. Check your source definitions for mistakes.

```bash
just validate-sources
```

You can also see every task ssab offers.

```bash
just --list
```

## Run your regular updates

Each pipeline, a workflow that prepares wiki edits, has its
own README. You'll find the problems each pipeline reports
and the settings you can change in that pipeline's README.

Replace `<file>` with the path to the file Grok gave you.
ssab saves the file on your computer and doesn't change the
wiki during this step.

Ingest a dump of data from Grok.

```bash
uv run python -m pipelines.posts.tracker.grok_ingest <file> --apply
```

Add new posts and videos to the wiki.

```bash
uv run python -m pipelines.posts.tracker.tracker_main --apply
```

Prepare a plan for new news and banner pages.

```bash
just run pipelines.news.main run
```

Create the news and banner pages in your plan.

```bash
just run pipelines.news.main apply
```

Fix sticker names, categories, and templates on the wiki.

```bash
uv run python -m pipelines.stickers.audit_fix.main --apply
```

Replace `<pack>` with the number of the sticker pack you
want to upload.

Upload a sticker pack to the wiki.

```bash
uv run python -m pipelines.stickers.uploads.upload_main <pack> --apply
```

You can also stop ssab from changing the wiki at all. Turn
off `wiki_writes` in `flags/sources/posts.yaml`, and ssab
won't change the wiki even when you add `--apply`.

You'll use backfills, which fill in older posts, and one-off
scripts only for maintenance. Read a one-off script before
you run the script.

## Change your settings

Change data files before you change code:

*   **`.env`**. You keep secrets and endpoints in `.env`.
    You never put secrets in YAML files.
*   **`sources/*.yaml`**. You choose which sources ssab
    checks. You turn each source on or off with `enabled`.
*   **`flags/`**. You keep your settings in `flags/`,
    including thresholds, series, and categories. You'll
    find a comment on every key, and tests reject bad keys.
*   **`core/edit-summaries.yaml`**. You list every edit
    summary ssab may use. The bot won't use a summary you
    haven't listed in this file.

You also fix names in data files next to the pipeline that
uses the names. You don't fix names in code.

## Fix problems ssab reports

Run one writer for each dataset at a time. ssab reports
these problems and skips the affected items:

*   ssab can't match an item to a counterpart.
*   ssab can't find a counterpart for an item.
*   ssab finds a page in an unexpected state.

Fix the data that caused the problem, and then run the
command again. You'll find plans and reports in `data/`.
Read [how ssab stores plans and reports](data/README.md)
when you need the details.

## Add a feed, platform, or pipeline

You can add a new feed by adding a `sources/*.yaml` entry.
Replace `<area>`, `<kind>`, and `<key>` with the area, kind,
and key for your new source. ssab creates the starting entry
for you.

Create the starting entry for a new source.

```bash
just add-source <area> <kind> <key>
```

You can add a new platform by adding a connector, the part
of ssab that checks one kind of source. Replace `<kind>`
with the kind of source you want to check. ssab creates the
starting files for you.

Create the starting files for a new connector.

```bash
just add-connector <kind>
```

You can add a new workflow by adding a pipeline. Your
pipeline prepares a plan, and the publisher, the only part
of ssab that writes to the wiki, carries out the plan.

Read [how to add a source, connector, or
pipeline](docs/adding-a-pipeline.md) before you start.

## Contribute your changes

Run these steps in order when you're ready to share your
changes.

Step 1 of 3. Run the checks.

```bash
just check
```

Step 2 of 3. Upload the large data files first.

```bash
git lfs push --all origin
```

Step 3 of 3. Upload your commits.

```bash
git push
```

Read [the style and commit rules for
ssab](AGENTS.md) before you contribute.

## Find your way around the repository

*   **`connectors/`**. Connectors check sources and return
    posts in a common shape.
*   **`core/`**. Core code loads your settings, runs
    pipelines, stores records, and publishes wiki edits.
*   **`pipelines/`**. Pipelines prepare plans for posts,
    news, videos, and stickers. Each pipeline has a README.
*   **`data/`**. You keep databases, plans, and reports in
    `data/`, and Git LFS tracks the large files.
*   **`tools/`**. Tools include the Go image matcher and
    repository helpers.

## Check the license

Project code uses CC0-1.0, and each file names the license
in an SPDX header. Vendored guides and `data/` keep their
own terms.
