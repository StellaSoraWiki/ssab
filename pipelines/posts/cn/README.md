# Fill in older Chinese posts

Use this backfill to fill in older Chinese Bilibili posts,
or to repair Chinese posts that were filed incorrectly. ssab
files each one as the counterpart of the same post in other
languages. You don't need it for new posts: the
[daily tracker](../tracker/README.md) files those for you.

## Before you start

Read [the limits of fetching Chinese
posts](../../../docs/BILIBILI_CN.md) first. Bilibili limits
how fast you can fetch, and ssab respects those limits for
you.

Run every command from the repository root. First, make sure
your `.env` file has your Bilibili account and IDs. Step 1
can't fetch anything without those details.

You'll run three steps in order. Step 1 gathers the posts,
and step 2 matches them. Step 3 uploads files to the wiki.

Don't worry about the numbers inside the module names. Step 1
runs `cn_step2`, and step 3 runs `cn_step5`. The numbers are
historical. Run the steps in the order shown here.

## Fill in the older Chinese posts

Step 1 of 3. Fetch the Chinese posts from Bilibili.

```bash
uv run -m pipelines.posts.cn.cn_step2_hunt_bilibili
```

Step 2 of 3. Match each Chinese post with its counterparts
in other languages.

```bash
uv run -m pipelines.posts.cn.cn_step3_match_prep
```

ssab confirms each match by comparing the images, so two
posts match only if they show the same image.

Before you upload anything, check the matches.

Check every match without uploading anything.

```bash
uv run -m pipelines.posts.cn.cn_step5_apply --verify-only
```

Read the results and the plan files in `data/`. Don't go on
until you're happy with the matches. If a match looks wrong,
fix the settings, then run step 2 again and repeat the check
before step 3.

Step 3 of 3. Upload the matched Chinese posts to the wiki.

```bash
uv run -m pipelines.posts.cn.cn_step5_apply --apply
```

## If something goes wrong

ssab checks every match again before it uploads anything. If
it finds a post it doesn't expect, it skips that post rather
than overwrite your work, and records the problem in
`cn-apply.log`.

Open the log and find the skipped post. Fix that post on the
wiki, or fix the settings that caused the problem. Then
repeat the check and step 3.

If a step stops early, you don't lose your place. ssab saves
your progress as it goes, so rerunning the step picks up
where you left off.

## Settings you might change

*   **`.env`**. Change this file when your Bilibili account
    or IDs change.
*   **`flags/connectors/bilibili.yaml`**. Edit it to change
    how long ssab waits between requests to Bilibili.

ssab stores posts and their matches in `data/ssab.db`, and
saves each plan in `data/`. You shouldn't need to edit the
database by hand.
