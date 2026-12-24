# ssab

ssab automates social media post and sticker workflows for a MediaWiki site.
It collects posts from the timeline service and Bilibili, matches media
across languages,
and manages wiki files and pages through Pywikibot and the MediaWiki API.

## Set up the project

1.  Install [uv], Git LFS, and either Podman or Docker with Compose.
2.  Clone the repository. From the repository root, pull the Git LFS files,
    install the locked dependencies, and copy the configuration template.

    ```sh
    git lfs pull
    uv sync --frozen
    cp .env.example .env
    ```

3.  Set the wiki credentials and endpoints in `.env`. Set `PYWIKIBOT_DIR` to
    the Pywikibot configuration directory. Provide the bot password through
    the environment or a protected local password file.
4.  Set the timeline service endpoints used by the tracker in `.env`. Set
    the account and feed identifiers for the polls you enable.

## Run the workflows

Run Python commands from the repository root with `uv run` to use the project
environment. Choose the command for the workflow you want to run.

| Workflow | Command |
| -------- | ------- |
| Sticker inventory and corrections | `uv run -m pipelines.stickers.audit_fix.main` |
| Sticker pack uploads | `uv run -m pipelines.stickers.uploads.upload_main` |
| Social Media Posts inventory | `uv run -m pipelines.posts.smp.smp_step1_inventory` |
| Stella Odyssey inventory | `uv run -m pipelines.posts.odyssey.step1_inventory` |
| Chinese-language post search | `uv run -m pipelines.posts.cn.cn_step2_hunt_bilibili` |
| Incremental post tracking | `uv run -m pipelines.posts.tracker.tracker_main` |
| Official news and banners | `uv run -m pipelines.news.main` |
| Video attachments | `uv run -m pipelines.videos.main` |
| Sticker packs | `uv run -m pipelines.stickers.main` |

The pipelines keep media in its original format, apply the English file
categories to translated post files, copy English descriptions as supplied, and
search series feeds incrementally. The `core/edit-summaries.yaml` file defines edit
summaries.

## Build the media matcher

Use the Go version named in `tools/sigmatch/go.mod` or later, and enable CGO for SQLite. From the repository root, run
these commands.

```sh
cd tools/sigmatch
go build -o sigmatch .
```

The matcher supports `ingest`, `match`, `validate`, and `cnmatch`. It stores signatures
in `data/signatures.db`. See the [media matcher documentation][sigmatch] for
command details.

## Run the Python tests

From the repository root, run the test suite.

```sh
uv run python -m unittest discover -s tests
```

## Repository layout

| Path | Contents |
| ---- | -------- |
| `connectors/` | Source clients for external services |
| `core/` | Configuration, storage, and shared helpers |
| `pipelines/posts/smp/` | Social Media Posts workflow |
| `pipelines/posts/odyssey/` | Stella Odyssey workflow |
| `pipelines/posts/cn/` | Bilibili Chinese-language workflow |
| `pipelines/posts/tracker/` | Incremental post tracker |
| `pipelines/news/` | Official news and banner workflow |
| `pipelines/videos/` | Video attachment workflow |
| `pipelines/stickers/` | Sticker pack workflow |
| `sources/` | Source definitions for each workflow |
| `pipelines/stickers/audit_fix/` | Sticker inventory and corrections |
| `pipelines/stickers/uploads/` | Sticker pack uploads |
| `tools/sigmatch/` | Go media matcher and SQLite signature store |
| `one_shots/` | Standalone maintenance scripts |
| `data/` | Pipeline databases and structured records |
| `flags/` | Operational settings and feature switches |

Git LFS tracks the SQLite databases and structured pipeline data in `data/`.
Media files, archives, and caches stay outside version control. See the
[pipeline data documentation][data] for database ownership and schemas.

Before you push commits, upload the LFS objects first:

```sh
git lfs push --all origin
git push
```

The remote rejects a push that references LFS objects it does not have
yet, so a plain `git push` fails when a commit adds or updates a file in
`data/`.

[uv]: https://docs.astral.sh/uv/
[sigmatch]: tools/sigmatch/README.md
[data]: data/README.md

## Writing style

Documentation and user-facing text follow the [Microsoft Writing Style Guide](https://learn.microsoft.com/en-us/style-guide/welcome/). Use short sentences, active voice, sentence-style headings, direct instructions, and clear next steps. Avoid technical implementation details or file path listings in evergreen user guides to reduce maintenance bloat.

Commit messages follow the [Gerrit guide to crafting changes](https://gerrit-review.googlesource.com/Documentation/dev-crafting-changes.html). Keep subjects short and imperative. Keep bodies succinct, and explain why the change is needed.
