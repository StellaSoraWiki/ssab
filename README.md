# ssab

Stella Sora Wiki automation: the social-media post pipelines and the
sticker pipelines, merged into one harness. Codename: **ssab**.

It tracks English, Japanese, and Korean posts via pacchi and Chinese
posts via Bilibili. It matches images across languages and updates wiki
files and pages through Pywikibot and the MediaWiki API. Edit summaries
come from `edit-summaries.yaml`.

## Layout

| Folder | What |
|---|---|
| `shared/` | Shared code/constants: wiki API, summaries, downloads, sticker name parsing |
| `posts/smp/` | Social Media Posts pipeline (EN/JP/KR) |
| `posts/odyssey/` | Stella Odyssey pipeline |
| `posts/cn/` | Bilibili CN pipeline (see `BILIBILI_CN.md`) |
| `posts/tracker/` | Daily incremental tracker |
| `stickers/audit_fix/` | Sticker audit + fix pass |
| `stickers/uploads/` | Sticker pack uploads |
| `tools/sigmatch/` | Go perceptual-signature matcher (SQLite store) |
| `one_shots/` | Dated one-shot scripts, kept for provenance, not re-run routinely |
| `data/` | Pipeline and signature databases, plus JSON artifacts (Git LFS) |

Each subfolder has its own README.

## Setup (host, uv)

Requires [uv](https://docs.astral.sh/uv) and Git LFS.

```bash
git clone https://github.com/StellaSoraWiki/ssab.git
cd ssab
git lfs pull            # data/*.db and data/*.json
uv sync --frozen        # pinned Python + dependencies from uv.lock
cp .env.example .env    # fill in wiki user, accounts, feed settings
```

Set `WIKI_API`, `WIKI_USERNAME`, `USER_AGENT`, and `PYWIKIBOT_DIR`
in `.env` for wiki writes. Point `PYWIKIBOT_DIR` to the directory
containing the supplied `user-config.py`. In the container, use `/app`.

Create a bot password at `Special:BotPasswords` with the rights needed
by your commands. Set `WIKI_BOT_PASSWORD_NAME` and `WIKI_BOT_PASSWORD`
in `.env`, or use `user-passwords.py` in `PYWIKIBOT_DIR` and restrict
its permissions to your account.

Set `PACCHI_BASE` to the service the tracker fetches from and
`PACCHI_POST_BASE` to the base URL cited on wiki pages. Fill in the
account and feed identifiers for the polls you enable.

Use a pacchi feed that allows automated requests. If the feed requires a
browser challenge, set `switches.search` and `switches.timeline` to
`false` in your local `posts.yaml` until you have an endpoint that allows
the tracker to fetch both.

The `flags/` directory contains operational settings and feature switches.
Set `SSAB_FLAGS_DIR` to a directory containing partial YAML files with the
same names to apply local overrides. For example, this `posts.yaml`
override disables wiki writes while allowing the tracker to fetch and
report.

```yaml
switches:
  wiki_writes: false
```

## Setup (container, recommended)

Like StellaSoraBot: Podman 4+ or Docker with Compose, then

```bash
mkdir -p apicache
podman compose up -d --build
podman compose exec bot uv run -m posts.tracker.tracker_main --help
```

## Build the Go matcher

Host (Go 1.23+, CGO for SQLite):

```bash
cd tools/sigmatch && go build -o sigmatch . && cd ../..
```

The container build does this automatically. Usage:
`tools/sigmatch/sigmatch ingest|match|validate` — see
`tools/sigmatch/README.md`. The binary itself is gitignored; the
signature database (`data/signatures.db`) is in Git LFS.

## Run

Everything runs as a module with `uv run -m`:

```bash
uv run -m stickers.audit_fix.main          # sticker sweep -> plan -> apply
uv run -m stickers.uploads.upload_main     # sticker pack uploads
uv run -m posts.smp.smp_step1_inventory    # SMP pipeline, step by step
uv run -m posts.odyssey.step1_inventory    # Odyssey pipeline
uv run -m posts.cn.cn_step2_hunt_bilibili  # CN (Bilibili) hunt
uv run -m posts.tracker.tracker_main       # daily incremental tracker
```

Rules baked into the pipelines: files are uploaded in their source-native
format (never converted); non-EN post files mirror the EN file's
categories; the English description columns are copied verbatim from the
EN post; series searches are incremental only.

## Data & LFS

`data/ssab.db`, `data/signatures.db`, and pipeline JSON in `data/` use
Git LFS. See the [database format and migration instructions](data/README.md).
Images, zips, sticker packs, and caches are never committed.
