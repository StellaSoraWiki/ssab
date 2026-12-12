# Fill in older Chinese posts

You'll use this backfill when you want to fill in older
Chinese Bilibili posts, or repair Chinese posts that were
filed wrong. Each Chinese post becomes the counterpart of the
same post in the other languages. You don't need this
backfill for new posts. The
[daily tracker](../tracker/README.md) files those for you.

Before you start, read
[the limits of fetching Chinese posts](../../../docs/BILIBILI_CN.md).
Bilibili limits how fast you can fetch, and ssab respects
those limits for you.

## Before you start

Run every command from the repository root. First, make sure
your `.env` file has your Bilibili account and IDs. Step 1
can't fetch anything without them.

You'll run three steps in order. Steps 1 and 2 only gather
information and match posts. Step 3 uploads files to the
wiki.

Don't worry about the numbers inside the module names. Step 1
runs `cn_step2`, and step 3 runs `cn_step5`. The numbers are
historical. Run the steps in the order shown here.

## Fill in the older Chinese posts

Step 1 of 3. Fetch the Chinese posts from Bilibili.

```bash
uv run -m pipelines.posts.cn.cn_step2_hunt_bilibili
```

Step 2 of 3. Match each Chinese post with its counterparts in
the other languages.

```bash
uv run -m pipelines.posts.cn.cn_step3_match_prep
```

ssab confirms each match by comparing the images. Two posts
match only when ssab can tell they show the same image.

Before you upload anything, check the matches. This command
checks every match and uploads nothing.

```bash
uv run -m pipelines.posts.cn.cn_step5_apply --verify-only
```

Read the results, and look at the plan files ssab saved as
JSON in `data/`. Don't go on until you're happy with the
matches. If a match looks wrong, fix the settings, then run
steps 2 and 3 again, starting with the check.

Step 3 of 3. Upload the matched Chinese posts to the wiki.

```bash
uv run -m pipelines.posts.cn.cn_step5_apply --apply
```

## If something goes wrong

ssab checks every match again before ssab uploads anything.
When ssab finds a post it doesn't expect, ssab skips that
post instead of overwriting your work, and records the
problem in `cn-apply.log`.

Open `cn-apply.log` and find the post ssab skipped. Fix the
post on the wiki, or fix the settings that led ssab astray.
Then run step 3 again, starting with the check.

You don't lose your place when a step stops early. ssab saves
your progress as you go, so when you run a step again, ssab
picks up where you left off.

## Settings you might change

*   **`.env`**. Change this file when your Bilibili account
    or IDs change.
*   **`flags/connectors/bilibili.yaml`**. Change this file
    when Bilibili asks ssab to slow down, or when you need
    ssab to wait longer between requests.

ssab stores the posts and matches in `data/ssab.db`, and
saves each plan as a JSON file in `data/`. You shouldn't need
to edit the database by hand.
