# Fill in older Stella Odyssey posts

Use this backfill to fill in older posts on the Stella
Odyssey page, or to repair rows that are wrong. You don't
need it for new posts: the
[daily tracker](../tracker/README.md) files those for you.

## Before you start

Run every command from the repository root. You'll run five
steps in order. Steps 1 to 3 only gather information. Step 4
writes a plan, and step 5 changes the wiki.

## Fill in the older posts

Step 1 of 5. List the posts ssab already knows about.

```bash
uv run -m pipelines.posts.odyssey.step1_inventory
```

Step 2 of 5. Search for posts that are still missing.

```bash
uv run -m pipelines.posts.odyssey.step2_hunt
```

Step 3 of 5. Match each post with its counterparts in other
languages.

```bash
uv run -m pipelines.posts.odyssey.step3_match
```

Step 4 of 5. Write the plan, the list of changes ssab wants
to make.

```bash
uv run -m pipelines.posts.odyssey.step4_plan
```

Now read the plan in `data/odyssey_plan.json`. Don't go on
until you're happy with every change in it. If a change
looks wrong, fix the settings or the stored posts, then run
step 4 again.

Step 5 of 5. Apply the plan to the wiki.

```bash
uv run -m pipelines.posts.odyssey.step5_apply --apply
```

## If something goes wrong

ssab leaves correct rows alone. If it finds a row it doesn't
expect, it skips that row rather than overwrite your work,
and records the problem in `pilot-apply.log`. The log's name
is historical; you're in the right place.

Open the log and find the skipped row. Fix that row on the
wiki, or fix the settings that caused the problem. Then run
steps 4 and 5 again.

## Settings you might change

You might change **`flags/sources/posts.yaml`** when you
change the categories for Stella Odyssey images, or how
strictly ssab matches posts across languages.

ssab stores posts and their matches in `data/ssab.db`. You
shouldn't need to edit the database by hand.
