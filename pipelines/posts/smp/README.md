# Social Media Posts backfill

**Backfill only. Plans by default. `--apply` writes.**

Maintains the Social Media Posts page. Pools are backfilled.
Routine filing is the [tracker's](../tracker/README.md) job.

## Run the backfill

```bash
uv run -m pipelines.posts.smp.smp_step1_inventory
uv run -m pipelines.posts.smp.smp_step2_hunt
uv run -m pipelines.posts.smp.smp_step2b_timeline
uv run -m pipelines.posts.smp.smp_step2c_windows
uv run -m pipelines.posts.smp.smp_step2d_extra
uv run -m pipelines.posts.smp.smp_step3b_wiki_evidence
uv run -m pipelines.posts.smp.smp_step4_plan
uv run -m pipelines.posts.smp.smp_step5_apply --apply
uv run -m pipelines.posts.smp.smp_step6_verify
```

Steps inventory, hunt, collect matching evidence, plan,
apply, and verify, in that order. `--series NAME ...` on the
apply step limits the run.

## Handle exceptions

Target state reached: skipped. Unexpected state: skipped and
reported in `smp-apply.log`, never overwritten.

## Configure the backfill

*   **`flags/sources/posts.yaml`**. Series order and switches.
*   **`backfill_windows.yaml`**. Backfill windows.
*   **`data/ssab.db`**. Pools and matches. Plan in
    `data/smp_plan.json`.
