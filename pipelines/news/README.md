# Official news and banners

**Routine. `run` plans. `apply` writes.**

Dumps official news posts, extracts limited banners from the
English posts, and creates banner and banner series pages.
English is authoritative. Other languages corroborate.

## Run the news pipeline

```bash
just run pipelines.news.main run --backfill
just run pipelines.news.main apply
just run pipelines.news.main verify
```

Review `data/news_plan.json` between `run` and `apply`.
`verify` checks the Main Page window. First dump needs
`--backfill`. Later dumps stop at known posts.

## Handle exceptions

No English announcement, no page. Exceptions print as
`EXCEPTION` lines and land in the plan file. Names, periods,
and featured items are never guessed.

## Configure the news pipeline

*   **`sources/news.yaml`**. Sources and `enabled` toggles.
*   **`flags/sources/news.yaml`**. Stage switches.
