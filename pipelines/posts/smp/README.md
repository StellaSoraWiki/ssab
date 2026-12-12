# Social Media Posts backfill

Maintains the Social Media Posts page. Pools are backfilled.
Routine filing is the [tracker's](../tracker/README.md) job.
Run this only to repair or extend the backfill.

## Run it

In order, from the repository root:

1.  `smp_step1_inventory`: read the wiki table and file lists.
2.  `smp_step2_hunt` (+ `2b`, `2c`, `2d`): find posts.
3.  `smp_step3b_wiki_evidence`: matching evidence.
4.  `smp_step4_plan`: build `data/smp_plan.json`.
5.  `smp_step5_apply`: upload and update the table.
6.  `smp_step6_verify`: verify live state.

Prefix each with `uv run -m pipelines.posts.smp.`. Step 5
plans by default. `--apply` writes. `--series NAME ...`
limits the run. `wiki_writes` overrides `--apply`.

## Exceptions

Target state reached: skipped. Unexpected state: skipped and
reported, never overwritten.

## Configuration

*   `flags/sources/posts.yaml`: series order and switches.
*   `backfill_windows.yaml`: backfill windows.
*   `data/ssab.db`: pools and matches.
*   `core/edit-summaries.yaml`: edit summaries.
