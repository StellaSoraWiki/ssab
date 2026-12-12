# Official news and banners

Dumps official news posts, extracts limited banners from the
English posts, and creates banner and banner series pages.
English is authoritative. Other languages corroborate.

## Run it

```sh
just run pipelines.news.main run --backfill  # dump, extract, plan
just run pipelines.news.main apply           # write to the wiki
just run pipelines.news.main verify          # check Main Page window
```

`run` never writes to the wiki. Review `data/news_plan.json`,
then `apply`. First dump needs `--backfill`. Later dumps stop
at known posts.

## Exceptions

No English announcement, no page. The banner is reported for a
human. Names, periods, and featured items are never guessed.

## Configuration

*   `sources/news.yaml`: sources and `enabled` toggles.
*   `flags/sources/news.yaml`: stage switches.
*   `core/edit-summaries.yaml`: edit summaries.
