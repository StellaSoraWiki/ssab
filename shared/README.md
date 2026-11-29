# shared

`common.py` is the single shared module: environment-driven config
(`WIKI_API`, `WIKI_USERNAME`, `USER_AGENT`, `PACCHI_BASE`, X accounts,
`BILIBILI_MID` — see `.env.example`), MediaWiki `api_get`,
`load_summaries` (from root `edit-summaries.yaml`), `curl_bytes` /
`curl_cached`, JSON state I/O in `data/`, X snowflake decoding, and
sticker file-name parsing (`parse_name`, `rename_target`).

`legacy_matcher.py` is the retired Python perceptual matcher, kept only
because older prep steps import its signature helpers. New matching goes
through the Go engine in `tools/sigmatch/`.
