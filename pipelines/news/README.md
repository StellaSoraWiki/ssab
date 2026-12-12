# Official news and banners

Run this pipeline as part of your regular routine. It
downloads the official news posts and creates the wiki
pages for limited banners and banner series.

It reads each banner's name, dates, and featured items
from the English post. Posts in other languages can
confirm those details, but they never override it.

## Create the banner pages

Run these three steps in order.

Step 1 of 3. Download the news posts and write the plan,
the list of pages to create. Keep `--backfill` the first
time you run this pipeline, so the download includes
older posts too.

```bash
just run pipelines.news.main run --backfill
```

On later runs, remove `--backfill`. The download then
stops when it reaches posts you've already downloaded.

Before you continue, read `data/news_plan.json` and check
that each page it lists belongs on the wiki.

Step 2 of 3. Create those pages on the wiki.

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
skips that banner. Each problem appears on a line starting
with `EXCEPTION` and in the plan file. The pipeline never
invents a name, date, or featured item. Fix the post or
the settings, then run the three steps again.

## Settings you might change

*   **`sources/news.yaml`**. Turn a news source on or off.
*   **`flags/sources/news.yaml`**. Turn one of its steps
    on or off.
