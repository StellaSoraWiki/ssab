# Stella Odyssey backfill

Use these steps to fill in older posts on the Stella Odyssey
page, or to repair the page. New posts are filed by the
[tracker](../tracker/README.md), not here.

Run the steps in order. Nothing changes on the wiki until the
apply step at the end. The earlier steps only gather
information and prepare a list of changes.

## Run the backfill

List the posts that are already known:

```bash
uv run -m pipelines.posts.odyssey.step1_inventory
```

Search for posts that are still missing:

```bash
uv run -m pipelines.posts.odyssey.step2_hunt
```

Match posts in different languages to each other:

```bash
uv run -m pipelines.posts.odyssey.step3_match
```

Prepare the list of changes to make:

```bash
uv run -m pipelines.posts.odyssey.step4_plan
```

Make the changes on the wiki:

```bash
uv run -m pipelines.posts.odyssey.step5_apply --apply
```

## Handle exceptions

If part of the page is already correct, it is left alone. If
something is not as expected, it is skipped and recorded in
`pilot-apply.log` instead of being overwritten.

## Configure the backfill

*   **`flags/sources/posts.yaml`**. Series and switches.
*   **`data/ssab.db`**. Stored posts and matches. The list of
    changes is saved in `data/odyssey_plan.json`.
