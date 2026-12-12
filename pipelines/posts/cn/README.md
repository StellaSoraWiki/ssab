# Fill in older Chinese posts

Backfill only. Files older or wrongly filed Chinese
Bilibili posts as counterparts of posts in other
languages.

New posts. Use the [daily tracker](../tracker/README.md).

*   Bilibili limits. Read [the limits of fetching
    Chinese posts](../../../docs/BILIBILI_CN.md) first;
    ssab respects them.
*   `.env` required. Bilibili account and IDs, or
    step 1 fetches nothing.

## Fetch and match the Chinese posts

Step 1 of 3. Fetch the posts from Bilibili.

```bash
uv run -m pipelines.posts.cn.cn_step2_hunt_bilibili
```

Step 2 of 3. Match counterparts across languages.

```bash
uv run -m pipelines.posts.cn.cn_step3_match_prep
```

Matches are image-verified. Same image only.

Check every match without uploading anything.

```bash
uv run -m pipelines.posts.cn.cn_step5_apply --verify-only
```

Stop. Read the results and `data/cn_plan.json`.
Wrong match? Fix the settings, rerun step 2, and repeat
this check before step 3.

## Upload the matched posts

Step 3 of 3. Upload the matched Chinese posts to the wiki.

```bash
uv run -m pipelines.posts.cn.cn_step5_apply --apply
```

## Fix a skipped Chinese post

*   Unexpected post. Skipped, never overwritten;
    recorded in `cn-apply.log`.
*   Fix. Edit the wiki post or settings, then
    repeat the check and step 3.
*   Stopped early. Progress is saved. Rerunning a
    step resumes where it left off.

## Settings

*   `.env`. Bilibili account and IDs.
*   `flags/connectors/bilibili.yaml`. Wait between Bilibili requests.
