# Fill in older Stella Odyssey posts

You'll use this backfill when you want to fill in older posts
on the Stella Odyssey page, or repair rows that are wrong.
You don't need it for new posts. The
[daily tracker](../tracker/README.md) files those for you.

## Before you start

Run every command from the repository root. You'll run five
steps in order. Steps 1 to 4 only gather information and
write a plan. Step 5 changes the wiki.

## Fill in the older posts

Step 1 of 5. List the posts ssab already knows about.

```bash
uv run -m pipelines.posts.odyssey.step1_inventory
```

Step 2 of 5. Search for posts that are still missing.

```bash
uv run -m pipelines.posts.odyssey.step2_hunt
```

Step 3 of 5. Match each post with its counterparts in the
other languages.

```bash
uv run -m pipelines.posts.odyssey.step3_match
```

Step 4 of 5. Write the plan: the list of changes ssab wants
to make.

```bash
uv run -m pipelines.posts.odyssey.step4_plan
```

Now read the plan in `data/odyssey_plan.json`. Don't go on
until you're happy with every change in the plan. If a change
looks wrong, fix the settings or the stored posts, then run
step 4 again.

Step 5 of 5. Apply the plan to the wiki.

```bash
uv run -m pipelines.posts.odyssey.step5_apply --apply
```

## If something goes wrong

ssab leaves rows that are already correct alone. When ssab
finds a row it doesn't expect, ssab skips that row instead of
overwriting your work, and records the problem in
`pilot-apply.log`. (The log's name is historical. You're in
the right place.)

Open `pilot-apply.log` and find the row ssab skipped. Fix
the row on the wiki, or fix the settings that led ssab
astray. Then run steps 4 and 5 again.

## Settings you might change

*   **`flags/sources/posts.yaml`**. Change this file when you
    change the categories for Stella Odyssey images, or how
    strictly ssab matches posts across languages.

ssab stores the posts and matches in `data/ssab.db`. You
shouldn't need to edit the database by hand.
