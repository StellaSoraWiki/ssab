# Pipeline databases

The two SQLite databases in this directory are tracked with Git LFS. Set
`SSAB_DATA` to use another data directory. Both Python and Go also read that
setting from the repository's local `.env` file.

## Pipeline state in `ssab.db`

Python owns the schema and writes the post pools, wiki inventories, match
results, and tracker checkpoints. Go's `sigmatch ingest` reads pools,
inventories, and match references. `sigmatch validate` reads the preserved
verdict baselines. `sigmatch cnmatch` reads the CN pool and SMP and Odyssey inputs and
writes the current CN match and its previous version in one transaction.

```sql
CREATE TABLE records (
    name TEXT PRIMARY KEY NOT NULL,
    payload TEXT NOT NULL CHECK (json_valid(payload))
) WITHOUT ROWID;
```

Each row stores one logical pipeline snapshot. Names retain their former JSON
basenames so that readers can use the same record shapes. The SQL key locates
the snapshot and the JSON payload preserves its original top-level shape,
nested fields, and list order.

| Record names | Payload |
| --- | --- |
| `smp_posts_*.json` | Timeline lists, window and extra pools, direct posts, and searches grouped by query and language. Post records retain source links, timestamps, text, and ordered image and video URLs. |
| `odyssey_posts.json`, `cn_posts_bilibili.json` | Post lists grouped by language. |
| `smp_posts_timeline_*.json.cursor`, `cn_posts_bilibili.meta.json` | Pacchi paging URL and Bilibili backfill metadata, respectively. Each commits with its pool. |
| `smp_rows.json`, `odyssey_rows.json` | Wiki table rows and their linked posts. |
| `smp_files.json`, `odyssey_files.json`, `wiki_extra_files.json`, `smp_wiki_evidence.json` | File inventories, source URLs, and wiki match evidence. |
| `smp_match.json`, `odyssey_match.json`, `cn_match.json`, `cn_match_prep_partial.json` | Match rows, recorded verdicts, candidates, and exceptions. |
| `tracker_state.json`, `tracker_report.json` | Processed IDs, frontiers, run history, and the latest run report. The final live checkpoint includes the updated SMP and Odyssey rows and matches. A dry run publishes its report and can refresh the fetch pools. |
| `baseline/smp_match.json`, `baseline/odyssey_match.json`, `baseline/cn_match.json` | Import-time verdicts for matcher comparison. Normal pipeline writes use the current match keys. |

SQLite serializes write transactions. Python and Go wait for locks using
`busy_timeout_ms` in the `sigmatch` flags. A failed transaction rolls back
the entire checkpoint. Run one pipeline writer per dataset at a time because a
checkpoint replaces complete snapshots assembled outside the write transaction.

To migrate an existing data directory, hydrate its Git LFS files, stop
pipeline writers, and run this command from the repository root:

```bash
uv run -m shared.migrate_storage --replace-current
```

Use this command for the initial upgrade when the legacy files are your
current state. It replaces the corresponding live records, including
records in the bundled database, and preserves existing verdict baselines.
Omit `--replace-current` to import only missing records. An interrupted
Bilibili backfill using a custom metadata file can resume with its original
`--meta-out` value. The next checkpoint stores that metadata with the pool.
Keep the imported JSON files through the matcher cutover gate. Plans,
one-off apply checkpoints and reports, and the static
`stickers_inventory.json` remain JSON. Flags and edit summaries remain YAML.

## Matcher signatures in `signatures.db`

Go owns this SQLite database in WAL mode. `sigmatch ingest` inserts image
signatures. `match`, `validate`, `cnmatch`, and `stats` query the store.
`SSAB_SIGNATURE_DB` overrides the path.

The `images` table uses an integer primary key `id` and a unique key on
`(corpus, post_id, image_index, kind)`. The kinds are `image`, `gif`, and
`video`. `post_id` contains a post ID or a filename, and `image_index`
uses zero-based indexing. `ts_ms` is the optional Unix timestamp in
milliseconds. `source` holds a URL or local path. `width` and `height`
record the dimensions of the signature input. `lum` is the truncated mean
of the `gray64` bytes.

| BLOB column | Format |
| --- | --- |
| `sig` | 12,288 bytes of interleaved RGB for a 64 × 64 image, or the first sample of a GIF. A video contributes one extracted frame. |
| `gray64` | 4,096 grayscale bytes for shifted comparison. |
| `gray8` | 64 block-averaged grayscale bytes for candidate filtering. |
| `framesig` | GIF-only concatenated RGB samples in frame order, 12,288 bytes per sample and eight samples by default. Samples use composited, premultiplied pixels. |

Indexes cover `(corpus, ts_ms)`, `post_id`, and `lum`.
