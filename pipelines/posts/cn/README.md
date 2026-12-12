# Chinese post backfill

**Backfill only. Plans by default. `--apply` writes.**

Files Chinese Bilibili posts as counterparts. Pools are
backfilled. Routine filing is the
[tracker's](../tracker/README.md) job. See
`docs/BILIBILI_CN.md` for route limits.

## Run the backfill

```bash
uv run -m pipelines.posts.cn.cn_step2_hunt_bilibili
uv run -m pipelines.posts.cn.cn_step3_match_prep
uv run -m pipelines.posts.cn.cn_step5_apply --apply
```

Steps fetch, prepare candidates, and apply, in that order.
Identity checks use `tools/sigmatch/` (`cnmatch`).
`--verify-only` on the apply step only checks.

## Handle exceptions

Identity is verified before upload. Unexpected states are
reported in `cn-apply.log` and skipped. Work is checkpointed.
Reruns resume.

## Configure the backfill

*   **`flags/connectors/bilibili.yaml`**. Bilibili settings.
*   **`.env`**. Bilibili account and IDs.
*   **`data/ssab.db`**. Pools and matches. Plans are JSON in
    `data/`.
