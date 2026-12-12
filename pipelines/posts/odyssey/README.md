# Fill in older Stella Odyssey posts

Backfill only: missing older posts; wrong rows.

New posts: [daily tracker](../tracker/README.md).

Steps 1 to 4: wiki unchanged. Step 5 does.

## Gather and match the missing posts

Step 1 of 5. List known posts.

```bash
uv run -m pipelines.posts.odyssey.step1_inventory
```

Step 2 of 5. Search for missing posts.

```bash
uv run -m pipelines.posts.odyssey.step2_hunt
```

Step 3 of 5. Match counterparts across languages.

```bash
uv run -m pipelines.posts.odyssey.step3_match
```

## Plan, then apply

Step 4 of 5. Write the plan.

```bash
uv run -m pipelines.posts.odyssey.step4_plan
```

Stop. Read `data/odyssey_plan.json`. Wrong change?
Fix settings or stored posts; rerun step 4.

Step 5 of 5. Apply the plan.

```bash
uv run -m pipelines.posts.odyssey.step5_apply --apply
```

## Fix a skipped row

*   Correct rows. Left alone.
*   Unexpected row. Skipped, never overwritten;
    recorded in `pilot-apply.log`.
*   Fix. Edit the wiki row or settings; rerun steps
    4 and 5.

## Settings

*   `flags/sources/posts.yaml`. Image categories;
    post-matching strictness.
