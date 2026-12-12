# Official news and banners

This workflow dumps posts from the official news sites into the
pipeline database, extracts limited banner announcements from the
English posts, and creates the missing banner pages and banner
series pages on the wiki.

English posts are authoritative for banner names, periods, featured
items, and images. Other languages corroborate and link to the same
banner records.

## Run it

Run the stages from the repository root:

```sh
just run pipelines.news.main run --backfill  # dump, extract, and plan
just run pipelines.news.main apply           # upload images, create pages
just run pipelines.news.main verify          # check the Main Page window
```

`run` never writes to the wiki. It writes `data/news_plan.json` and
prints every upload, page creation, series page creation, link edit,
and exception. Review the plan, then run `apply` to write. The first
dump is a backfill (`--backfill`). Later dumps are incremental and
stop at posts the database already knows.

## Exceptions

A banner with no English announcement is reported as an exception
and gets no page. Exceptions need a human decision. The pipeline
never guesses a banner name, period, or featured item.

## Configuration

*   Sources are defined in `sources/news.yaml`. Each source's
    `enabled` field controls whether it participates.
*   Stage switches (dump, extract, generate, upload) are in
    `flags/sources/news.yaml`.
*   Edit summaries come from `core/edit-summaries.yaml`.
