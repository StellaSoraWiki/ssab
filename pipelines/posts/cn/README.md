# Chinese post backfill

Files Chinese Bilibili posts as counterparts. Pools are
backfilled. Routine filing is the
[tracker's](../tracker/README.md) job. See
`docs/BILIBILI_CN.md` for route limits.

## Run it

In order, from the repository root:

1.  `cn_step2_hunt_bilibili`: fetch into the Chinese pool.
2.  `cn_step3_match_prep`: prepare candidates. Identity checks
    use `tools/sigmatch/` (`cnmatch`).
3.  `cn_step5_apply`: upload and update the tables.

Prefix each with `uv run -m pipelines.posts.cn.`. Step 5 plans
by default. `--apply` writes. `--verify-only` only checks.
`wiki_writes` overrides `--apply`.

## Exceptions

Identity is verified before upload. Unexpected states are
reported and skipped. Work is checkpointed. Reruns resume.

## Configuration

*   `flags/connectors/bilibili.yaml`, `.env`: Bilibili setup.
*   `data/ssab.db`: pools and matches. Plans are JSON in
    `data/`.
*   `core/edit-summaries.yaml`: edit summaries.
