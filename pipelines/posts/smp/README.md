# Social Media Posts backfill

This backfill pipeline builds and maintains the wiki's Social
Media Posts page across English, Japanese, and Korean posts. The
pools are backfilled. Routine filing is the
[tracker's](../tracker/README.md) job. Run these steps only to
repair or extend the backfill.

## Run it

Run the steps in order from the repository root:

1.  `uv run -m pipelines.posts.smp.smp_step1_inventory` reads the
    wiki table and file lists.
2.  `smp_step2_hunt` (with `smp_step2b_timeline`,
    `smp_step2c_windows`, and `smp_step2d_extra`) finds posts in
    the search feeds.
3.  `smp_step3b_wiki_evidence` collects wiki-side evidence for
    matching. Matching itself uses the Go engine in
    `tools/sigmatch/`.
4.  `smp_step4_plan` builds the upload and edit plan in
    `data/smp_plan.json`.
5.  `smp_step5_apply` uploads files and updates the table.
6.  `smp_step6_verify` verifies the live state.

Step 5 plans by default and writes nothing to the wiki. Pass
`--apply` to write, and `--series NAME ...` to limit the run to
named series. The `wiki_writes` switch in
`flags/sources/posts.yaml` overrides `--apply`.

## Exceptions

Anything already in its target state is skipped. Anything in an
unexpected state is skipped and reported, never overwritten.
Problems need a human decision before a rerun.

## Configuration

*   Series order, languages, and switches are in
    `flags/sources/posts.yaml`.
*   Backfill windows are in `backfill_windows.yaml` in this
    directory.
*   Pools and match records are in `data/ssab.db`. Edit summaries
    come from `core/edit-summaries.yaml`.
