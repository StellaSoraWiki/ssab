# ssab

ssab automates social post and sticker workflows for a MediaWiki site. It
collects posts from Pacchi and Bilibili, matches media across languages,
and manages wiki files and pages through Pywikibot and the MediaWiki API.
Edit summaries are stored in `edit-summaries.yaml`.

## Repository layout

| Path | Purpose |
| --- | --- |
| `shared/` | Configuration, source clients, wiki helpers, media, and storage |
| `posts/smp/` | Social Media Posts workflow |
| `posts/odyssey/` | Stella Odyssey workflow |
| `posts/cn/` | Bilibili Chinese-language workflow |
| `posts/tracker/` | Incremental post tracker |
| `stickers/audit_fix/` | Sticker inventory and correction workflow |
| `stickers/uploads/` | Sticker pack uploads |
| `tools/sigmatch/` | Go media matcher and SQLite signature store |
| `one_shots/` | Standalone maintenance scripts |
| `data/` | Pipeline databases and structured records |
| `flags/` | Operational settings and feature switches |

## Setup

Install [uv](https://docs.astral.sh/uv/), Git LFS, and either Podman or Docker
with Compose. Clone the repository and install the locked dependencies:

```sh
git lfs pull
uv sync --frozen
cp .env.example .env
```

Use `uv run` for every Python command, test, and repository tool. Do not invoke
`python` or `python3` directly; `uv run` selects the project environment.

Set wiki credentials and endpoints in `.env`. Configure the Pywikibot
directory with `PYWIKIBOT_DIR` and provide bot-password credentials through
the environment or a protected local password file. Set `PACCHI_BASE` and
`PACCHI_POST_BASE` to the Pacchi endpoints used by the tracker, then set the
account and feed identifiers for enabled polls.

The `flags/` directory contains defaults. Set `SSAB_FLAGS_DIR` to a local
directory with same-named YAML files to override selected settings. For
example, this disables wiki writes:

```yaml
switches:
  wiki_writes: false
```

## Run

Run Python modules with `uv run -m`:

```sh
uv run -m stickers.audit_fix.main
uv run -m stickers.uploads.upload_main
uv run -m posts.smp.smp_step1_inventory
uv run -m posts.odyssey.step1_inventory
uv run -m posts.cn.cn_step2_hunt_bilibili
uv run -m posts.tracker.tracker_main
```

Run the Python test suite with `uv run python -m unittest discover -s tests`.

The pipelines preserve source-native file formats, mirror English categories
on translated post files, copy English descriptions as supplied, and search
series feeds incrementally.

## Go matcher

Build with Go 1.23 or later and CGO enabled for SQLite:

```sh
cd tools/sigmatch
go build -o sigmatch .
```

The command supports `ingest`, `match`, and `validate`. See
[`tools/sigmatch/README.md`](tools/sigmatch/README.md) for details. The
signature database is stored at `data/signatures.db`.

## Data

SQLite databases and structured pipeline data in `data/` use Git LFS. See
[`data/README.md`](data/README.md) for database ownership and schemas. Media
files, archives, and caches are kept outside version control.
