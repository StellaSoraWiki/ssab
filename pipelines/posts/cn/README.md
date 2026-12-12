# Chinese post backfill

Use these steps to fill in older Chinese Bilibili posts as
the counterparts of posts in other languages, or to repair
what was filed before. New posts are filed by the
[tracker](../tracker/README.md), not here. See
`docs/BILIBILI_CN.md` for the limits of the Bilibili route.

Run the steps in order. Nothing changes on the wiki until
the apply step at the end. The earlier steps only gather
information and work out which posts match.

## Run the backfill

Fetch the Chinese posts from Bilibili:

```bash
uv run -m pipelines.posts.cn.cn_step2_hunt_bilibili
```

Work out which Chinese post matches which other post:

```bash
uv run -m pipelines.posts.cn.cn_step3_match_prep
```

Upload the matched Chinese posts to the wiki:

```bash
uv run -m pipelines.posts.cn.cn_step5_apply --apply
```

To check the matches without uploading anything:

```bash
uv run -m pipelines.posts.cn.cn_step5_apply --verify-only
```

Matching checks use the image matcher in `tools/sigmatch/`
(`cnmatch`) to confirm two posts show the same image.

## Handle exceptions

Each match is checked before anything is uploaded. If
something is not as expected, it is skipped and recorded in
`cn-apply.log`. Progress is saved as the steps run, so
running a step again picks up where it left off.

## Configure the backfill

*   **`flags/connectors/bilibili.yaml`**. Bilibili settings.
*   **`.env`**. Bilibili account and IDs.
*   **`data/ssab.db`**. Stored posts and matches. Lists of
    changes are saved as JSON files in `data/`.
