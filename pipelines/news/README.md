# Official news and banners

You'll run this pipeline as part of your regular routine.
The pipeline downloads the official news posts and creates
the wiki pages for limited banners and banner series.

The pipeline reads each banner's name, dates, and featured
items from the English post. Posts in other languages only
confirm those details; they never override the English post.

## Create the banner pages

Run these three steps in order.

Step 1 of 3. Download the news posts and write the plan,
the list of pages to create. The first time you run this
pipeline, add `--backfill` so the download reads older
posts too.

```bash
just run pipelines.news.main run --backfill
```

After your first run, leave out `--backfill`. The download
then stops when it reaches posts you've already downloaded.

Read `data/news_plan.json` before you go on. Check that
every page in the plan should really exist.

Step 2 of 3. Create the pages in the plan on the wiki.

```bash
just run pipelines.news.main apply
```

Step 3 of 3. Check that the Main Page shows the right
banners.

```bash
just run pipelines.news.main verify
```

## If something goes wrong

If a banner has no English announcement, the pipeline
doesn't create its page. You'll find each problem on a line
starting with `EXCEPTION`, and in the plan file too. The
pipeline never invents a name, date, or featured item. Fix
the post or the settings, then run the three steps again.

## Settings you might change

*   **`sources/news.yaml`**. Turn a news source on or off.
*   **`flags/sources/news.yaml`**. Turn a step of this
    pipeline on or off.
