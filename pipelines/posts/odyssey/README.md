# Stella Odyssey backfill

This backfill pipeline maintains the Stella Odyssey comic series
page. The pools are backfilled. Routine filing is the
[tracker's](../tracker/README.md) job. Run these steps only to
repair or extend the backfill.

## Run it

Run the steps in order from the repository root:

1.  `uv run -m pipelines.posts.odyssey.step1_inventory` reads the
    wiki table and file lists.
2.  `step2_hunt` finds posts in the search feeds.
3.  `step3_match` matches counterparts.
4.  `step4_plan` builds the plan in `data/odyssey_plan.json`.
5.  `step5_apply` uploads files and updates the page.

Step 5 plans by default and writes nothing to the wiki. Pass
`--apply` to write. The `wiki_writes` switch in
`flags/sources/posts.yaml` overrides `--apply`.

## Exceptions

Anything already in its target state is skipped. Anything whose
live state matches neither the expected current state nor the
target state is skipped and reported, never overwritten.

## Configuration

*   Series and switches are in `flags/sources/posts.yaml`.
*   Pools and match records are in `data/ssab.db`. Edit summaries
    come from `core/edit-summaries.yaml`.
