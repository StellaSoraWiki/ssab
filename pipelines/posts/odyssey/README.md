# Stella Odyssey backfill

**Backfill only. Plans by default. `--apply` writes.**

Maintains the Stella Odyssey page. Pools are backfilled.
Routine filing is the [tracker's](../tracker/README.md) job.

## Run the backfill

```bash
uv run -m pipelines.posts.odyssey.step1_inventory
uv run -m pipelines.posts.odyssey.step2_hunt
uv run -m pipelines.posts.odyssey.step3_match
uv run -m pipelines.posts.odyssey.step4_plan
uv run -m pipelines.posts.odyssey.step5_apply --apply
```

Steps inventory, hunt, match, plan, and apply, in that order.

## Handle exceptions

Target state reached: skipped. Unexpected state: skipped and
reported in `pilot-apply.log`, never overwritten.

## Configure the backfill

*   **`flags/sources/posts.yaml`**. Series and switches.
*   **`data/ssab.db`**. Pools and matches. Plan in
    `data/odyssey_plan.json`.
