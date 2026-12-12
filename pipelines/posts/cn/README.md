# Chinese post backfill

This backfill pipeline files Chinese-language posts from Bilibili
as counterparts on the wiki. The pools are backfilled. Routine
Chinese filing is the [tracker's](../tracker/README.md) job. Run
these steps only to repair or extend the backfill. See
`docs/BILIBILI_CN.md` for the Bilibili route and its limits.

## Run it

Run the steps in order from the repository root:

1.  `uv run -m pipelines.posts.cn.cn_step2_hunt_bilibili` fetches
    posts into the Chinese pool.
2.  `cn_step3_match_prep` prepares match candidates. Identity
    checks use the Go engine in `tools/sigmatch/` (`cnmatch`).
3.  `cn_step5_apply` uploads files and updates the tables.

Step 5 plans by default and writes nothing to the wiki. Pass
`--apply` to write, or `--verify-only` to check the live state
and write nothing. The `wiki_writes` switch in
`flags/sources/posts.yaml` overrides `--apply`.

## Exceptions

File identity is verified against the signature store before any
upload. Unexpected page states are reported and skipped, never
overwritten. Completed work is checkpointed, so a rerun resumes.

## Configuration

*   Bilibili settings are in `flags/connectors/bilibili.yaml` and
    `.env`. See `.env.example`.
*   Pools and match records are in `data/ssab.db`. Plans and apply
    checkpoints are JSON files in `data/`. Edit summaries come
    from `core/edit-summaries.yaml`.
