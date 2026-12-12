# Official news and banners

Routine: limited banner and series pages from news.
English post wins: name, dates, featured items.
Other languages only confirm.

## Create the banner pages

Step 1 of 3. Download news and write the plan.
First run: keep `--backfill` (older posts).
Later runs stop at known posts.

```bash
just run pipelines.news.main run --backfill
```

Stop. Read `data/news_plan.json`.
Check every page belongs on the wiki.

Step 2 of 3. Create the planned pages.

```bash
just run pipelines.news.main apply
```

Step 3 of 3. Check the Main Page banners.

```bash
just run pipelines.news.main verify
```

## Fix a skipped banner

*   No English announcement. The banner is skipped.
*   Each problem. An `EXCEPTION` line and a plan
    entry appear.
*   Nothing invented. Name, date, and featured item
    are never guessed.

Fix the post or settings, then rerun steps 1 to 3.

## Settings

*   `sources/news.yaml`. News sources on or off.
*   `flags/sources/news.yaml`. Steps on or off:
    `dump`, `extract`, `generate`, `upload`.
