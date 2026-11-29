# ssab

Stella Sora Wiki automation: the social-media post pipelines and the
sticker pipelines, merged into one harness. Codename: **ssab**.

It tracks the official Stella Sora accounts (X EN/JP/KR via Pacchi/Nitter
search feeds, Bilibili for CN), matches post images across languages with
a Go perceptual-signature engine, and uploads/fixes files and pages on
the [Stella Sora Wiki](https://stellasora.miraheze.org) via Pywikibot and
the MediaWiki API. All edit summaries come from `edit-summaries.yaml`.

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
| `data/` | Generated state: `signatures.db` + pipeline JSON (Git LFS) |

Each subfolder has its own README.

## Setup (host, uv)

Requires [uv](https://docs.astral.sh/uv) and Git LFS.

```bash
git clone https://github.com/StellaSoraWiki/ssab.git
cd ssab
git lfs pull            # signatures.db + data/*.json
uv sync --frozen        # pinned Python + dependencies from uv.lock
cp .env.example .env    # fill in wiki user, accounts, feed settings
```

Wiki credentials (Pywikibot):

1. Create a bot password at `Special:BotPasswords` on the wiki with:
   basic rights, edit, create/edit/move pages, upload files,
   upload/replace/move files.
2. Write `user-passwords.py` in the repo root (see
   `user-passwords.py.example`), then `chmod 600 user-passwords.py`.
3. Edit `user-config.py` with your username, then
   `git update-index --skip-worktree user-config.py`.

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
uv run one_shots/2026-11-29-summary_restructure.py   # one-shots by path
```

Rules baked into the pipelines: files are uploaded in their source-native
format (never converted); non-EN post files mirror the EN file's
categories; the English description columns are copied verbatim from the
EN post; series searches are incremental only.

## Data & LFS

`data/signatures.db` and the non-one-shot pipeline JSON in `data/` are
tracked with Git LFS. Images, zips, sticker packs and caches are never
committed.
