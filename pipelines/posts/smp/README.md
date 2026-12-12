# Social Media Posts backfill

Use these steps to fill in older posts on the Social Media
Posts page, or to repair the page. New posts are filed by the
[tracker](../tracker/README.md), not here.

Run the steps in order. Nothing changes on the wiki until the
apply step near the end. The earlier steps only gather
information and prepare a list of changes.

## Run the backfill

List the posts that are already known:

```bash
uv run -m pipelines.posts.smp.smp_step1_inventory
```

Search for posts that are still missing:

```bash
uv run -m pipelines.posts.smp.smp_step2_hunt
```

Put the posts found so far in date order:

```bash
uv run -m pipelines.posts.smp.smp_step2b_timeline
```

Work out which date ranges still need searching:

```bash
uv run -m pipelines.posts.smp.smp_step2c_windows
```

Search those remaining date ranges:

```bash
uv run -m pipelines.posts.smp.smp_step2d_extra
```

Check the wiki for evidence of how posts match up:

```bash
uv run -m pipelines.posts.smp.smp_step3b_wiki_evidence
```

Prepare the list of changes to make:

```bash
uv run -m pipelines.posts.smp.smp_step4_plan
```

Make the changes on the wiki:

```bash
uv run -m pipelines.posts.smp.smp_step5_apply --apply
```

To change only some series, name them:

```bash
uv run -m pipelines.posts.smp.smp_step5_apply --apply --series NAME1 NAME2
```

Check that the page now looks right:

```bash
uv run -m pipelines.posts.smp.smp_step6_verify
```

## Handle exceptions

If part of the page is already correct, it is left alone. If
something is not as expected, it is skipped and recorded in
`smp-apply.log` instead of being overwritten.

## Configure the backfill

*   **`flags/sources/posts.yaml`**. Series order and switches.
*   **`backfill_windows.yaml`**. Date ranges to search.
*   **`data/ssab.db`**. Stored posts and matches. The list of
    changes is saved in `data/smp_plan.json`.
