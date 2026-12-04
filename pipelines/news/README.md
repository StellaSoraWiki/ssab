# Official news and banners

This workflow dumps posts from the official news sites into the
pipeline database, extracts limited banner announcements from the
English posts, and creates the missing banner pages and banner
series pages on the wiki.

Sources are defined in `sources/news.yaml` and polled through the
`official_news` adapter. Each source's `enabled` field controls
whether it participates. Pipeline stages are gated by the switches in
`flags/sources/news.yaml`: dump, extract, generate, and upload.

## Run the workflow

Run the stages from the repository root:

```sh
just run pipelines.news.main run --backfill   # dump, extract, and plan
just run pipelines.news.main apply            # upload images and create pages
just run pipelines.news.main verify           # check the Main Page window
```

The first dump is a backfill. Later dumps are incremental and stop at
posts the database already knows. The plan stage writes
`data/news_plan.json` and prints every upload, page creation, series
page creation, link edit, and exception before anything is written
to the wiki.

English posts are authoritative for banner names, periods, featured
items, and images. Japanese and Traditional Chinese posts corroborate
and link to the same banner records. A banner with no English
announcement is reported as an exception and gets no page.
