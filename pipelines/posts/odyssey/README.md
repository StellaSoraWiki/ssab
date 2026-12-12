# Stella Odyssey backfill

Maintains the Stella Odyssey page. Pools are backfilled.
Routine filing is the [tracker's](../tracker/README.md) job.

## Run it

In order, from the repository root:

1.  `step1_inventory`: read the wiki table and file lists.
2.  `step2_hunt`: find posts.
3.  `step3_match`: match counterparts.
4.  `step4_plan`: build `data/odyssey_plan.json`.
5.  `step5_apply`: upload and update the page.

Prefix each with `uv run -m pipelines.posts.odyssey.`. Step 5
plans by default. `--apply` writes. `wiki_writes` overrides
`--apply`.

## Exceptions

Target state reached: skipped. Unexpected state: skipped and
reported, never overwritten.

## Configuration

*   `flags/sources/posts.yaml`: series and switches.
*   `data/ssab.db`: pools and matches.
*   `core/edit-summaries.yaml`: edit summaries.
