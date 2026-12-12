# Fill in older Social Media Posts

Use this backfill to fill in older posts on the Social Media
Posts page, or to repair rows that are wrong. You don't need
it for new posts: the [daily tracker](../tracker/README.md)
files those for you.

## Before you start

Run every command from the repository root. You'll run nine
steps in order. Steps 1 to 6 only gather information. Step 7
writes a plan, step 8 changes the wiki, and step 9 checks
your work.

Don't worry about the numbers inside the module names, like
`step2b` and `step3b`. They're historical. Run the steps in
the order shown here.

## Fill in the older posts

Step 1 of 9. List the posts ssab already knows about.

```bash
uv run -m pipelines.posts.smp.smp_step1_inventory
```

Step 2 of 9. Search for posts that are still missing.

```bash
uv run -m pipelines.posts.smp.smp_step2_hunt
```

Step 3 of 9. Put the posts ssab found in date order.

```bash
uv run -m pipelines.posts.smp.smp_step2b_timeline
```

Step 4 of 9. Find the date ranges ssab still needs to search.

```bash
uv run -m pipelines.posts.smp.smp_step2c_windows
```

Step 5 of 9. Search those remaining date ranges.

```bash
uv run -m pipelines.posts.smp.smp_step2d_extra
```

Step 6 of 9. Check the wiki to see how posts in different
languages match each other.

```bash
uv run -m pipelines.posts.smp.smp_step3b_wiki_evidence
```

Step 7 of 9. Write the plan, the list of changes ssab wants
to make.

```bash
uv run -m pipelines.posts.smp.smp_step4_plan
```

Now read the plan in `data/smp_plan.json`. Don't go on until
you're happy with every change in it. If a change looks
wrong, fix the settings or the stored posts, then run step 7
again.

Step 8 of 9. Apply the plan to the wiki.

```bash
uv run -m pipelines.posts.smp.smp_step5_apply --apply
```

To change only some series, name them with `--series`.
Replace `<series>` with a series name, such as
`"Nova Manga"`. Name as many as you like.

Apply the plan to only those series.

```bash
uv run -m pipelines.posts.smp.smp_step5_apply --apply --series <series>
```

Step 9 of 9. Check that the page looks right.

```bash
uv run -m pipelines.posts.smp.smp_step6_verify
```

## If something goes wrong

ssab leaves correct rows alone. If it finds a row it doesn't
expect, it skips that row rather than overwrite your work,
and records the problem in `smp-apply.log`.

Open the log and find the skipped row. Fix that row on the
wiki, or fix the settings that caused the problem. Then run
steps 7 to 9 again.

## Settings you might change

*   **`flags/sources/posts.yaml`**. Change this file when you
    add a series, rename a wiki section, or change how
    strictly ssab matches posts across languages.
*   **`backfill_windows.yaml`** (in this directory). Edit it
    to change the date ranges ssab searches in steps 4 and 5.

ssab stores posts and their matches in `data/ssab.db`. You
shouldn't need to edit the database by hand.
