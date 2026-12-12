# Official news and banners

This is part of the regular routine. The first command below
works out what to change. The second command makes those
changes on the wiki.

It downloads the official news posts, reads the limited
banners from the English posts, and creates the banner pages
and banner series pages. The English post decides what is
true. The other languages only confirm it.

## Run the news pipeline

Download the news posts and work out which pages to create:

```bash
just run pipelines.news.main run --backfill
```

The first download needs `--backfill`. Leave it out after
that, and the download stops when it reaches posts it already
has. Before going on, read `data/news_plan.json` to see what
will change.

Create the pages listed in that file:

```bash
just run pipelines.news.main apply
```

Check that the Main Page shows the right banners:

```bash
just run pipelines.news.main verify
```

## Handle exceptions

If there is no English announcement, no page is created.
Problems are printed on lines starting with `EXCEPTION` and
saved in the plan file. Names, dates, and featured items are
never guessed.

## Configure the news pipeline

*   **`sources/news.yaml`**. The news sources, and whether
    each one is turned on.
*   **`flags/sources/news.yaml`**. Switches for each step.
