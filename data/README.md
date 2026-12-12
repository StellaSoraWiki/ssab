# Pipeline databases

The two SQLite databases in this directory are tracked with Git LFS. Set
`SSAB_DATA` to use another data directory. Both Python and Go also read that
setting from the repository's local `.env` file.

## Pipeline state in `ssab.db`

Python owns the schema and writes post pools, wiki inventories, match
results, and tracker checkpoints. Post pools are stored in `pool_posts`,
`pool_memberships`, and `post_media`; membership ordinals preserve source
order and duplicates. `pool_metadata` holds pool-level values such as custom
Bilibili backfill metadata. A post's publishing service, account, post ID, and
timestamp define its shared identity; differing observed payloads remain
separate. Indexes cover identity, account/timestamp, post ID, and membership
lookups. Match documents, including current matches and immutable baselines,
are stored relationally. `match_rows` stores ordered row identity and all
non-verdict fields, `match_verdicts` stores each present language verdict,
`match_exceptions` stores the ordered exception list, and `match_metadata`
preserves uncommon top-level fields and whether an exception list was present.
Rows are addressed by `(corpus, row_id, language)`, with verdict foreign keys
cascading when a row is removed. Match document snapshots
are not stored in `records`. Tracker state uses `tracker_values`,
`tracker_processed_ids`, and append-only `tracker_runs` rows. Post pool names
are compatibility names only; pool documents are not stored in `records`.
Other pipeline records remain in `records` until their caller migration.

```sql
CREATE TABLE records (
    name TEXT PRIMARY KEY NOT NULL,
    payload TEXT NOT NULL CHECK (json_valid(payload))
) WITHOUT ROWID;
```

The schema also includes normalized post, membership, media, match, and
tracker tables.

*   **`smp_posts_*.json`, `odyssey_posts.json`,
    `cn_posts_bilibili.json`**. Normalized memberships retain source
    order, duplicate appearances, search query and language provenance,
    post timestamps, and ordered image and video URLs. These
    compatibility names are not stored as `records` snapshots.
*   **`smp_posts_timeline_*.json.cursor`,
    `cn_posts_bilibili.meta.json`**. Timeline paging URL and Bilibili
    backfill metadata. Pool writes and sidecar metadata commit in one
    transaction.
*   **`smp_rows.json`, `odyssey_rows.json`**. Wiki table rows and their
    linked posts.
*   **`smp_files.json`, `odyssey_files.json`, `wiki_extra_files.json`,
    `smp_wiki_evidence.json`**. File inventories, source URLs, and wiki
    match evidence.
*   **`smp_match.json`, `odyssey_match.json`, `cn_match.json`**.
    Compatibility names for relational match rows, present language
    verdicts, uncommon fields, and exceptions.
*   **`cn_match_prep_partial.json`**. Atomic operator backup document
    retained in `records`.
*   **`tracker_state.json`, `tracker_report.json`**. Processed IDs,
    frontiers, run history, and the latest run report. The final live
    checkpoint includes the updated SMP and Odyssey rows and matches. A
    run that changes nothing on the wiki still saves its report and can
    refresh the fetch pools.
*   **`baseline/smp_match.json`, `baseline/odyssey_match.json`,
    `baseline/cn_match.json`**. Immutable relational import-time
    verdicts for matcher comparison.

SQLite serializes write transactions. Python and Go wait for locks using
`busy_timeout_ms` in the `sigmatch` flags. A failed transaction rolls back
the entire checkpoint. Pool writes update changed groups, reuse unchanged post
rows, and update media only when its ordered URLs change. Runtime tracker
checkpoints add processed IDs without deleting IDs discovered by another run.
Run one pipeline writer per dataset at a time.

To migrate an existing data directory, first download its
Git LFS files and stop anything that writes to the
databases. Then, from the repository root, migrate the
directory:

```bash
uv run -m core.migrate_storage --replace-current
```

Use this command for the initial upgrade when the legacy files are your
current state. It replaces corresponding current records and normalized pools,
and preserves existing verdict baselines. Omit `--replace-current` to import
only missing records. Source JSON files remain in place. An interrupted
Bilibili backfill using a custom metadata file can resume with its original
`--meta-out` value. The next checkpoint stores that metadata with the pool.
The repository ships migrated records in `ssab.db`. Keep a backup of
operator-owned JSON until you verify the import. Plans, one-off apply
checkpoints and reports, and the static `stickers_inventory.json` remain
JSON. Flags and edit summaries remain YAML.

## Matcher signatures in `signatures.db`

Go owns this SQLite database in WAL mode. `sigmatch ingest` writes wavelet
hashes (wHash). `match`, `validate`, `cnmatch`, and `stats` query the store.
Set `SSAB_SIGNATURE_DB` to use another path.

Schema version 2 records the version and hash algorithm in
`store_metadata`. The `whash_images` table uses an integer primary key
`id` and a unique key on
`(corpus, post_id, image_index, kind)`. The kinds are `image`, `gif`, and
`video`. `post_id` contains a post ID or a filename, and `image_index`
uses zero-based indexing. `ts_ms` is the optional Unix timestamp in
milliseconds. `source` holds a URL or local path. `width` and `height`
record the input dimensions. `hash_size` gives the side length of the square
hash grid. The default is 16, which produces a 256-bit hash.

*   **`hash`**. Packed bits in row-major order with the most significant
    bit first. A video contributes one extracted frame. A GIF stores its
    first sample here.
*   **`frame_hashes`**. For GIFs, eight packed hashes of composited
    samples in frame order.

Indexes cover `(corpus, ts_ms)` and `post_id`. The matcher compares the
candidate hashes by Hamming distance and averages aligned samples for GIFs.
The hash follows the Haar wHash reference with two deviations. It upscales
images smaller than the hash grid and snaps coefficients with absolute
value below `1e-12` to zero before thresholding.

Build a replacement database from the original media. Run
these commands in order, in the same terminal, from the
repository root. First make the sticker tree and media
caches available to the ingest process.

Build the matcher:

```bash
(cd tools/sigmatch && go build -o sigmatch .)
```

Point the matcher at the new database file:

```bash
export SSAB_SIGNATURE_DB="$PWD/data/signatures-whash.db"
```

Fill the new database from the original media:

```bash
tools/sigmatch/sigmatch ingest
```

Show what the new database contains:

```bash
tools/sigmatch/sigmatch stats
```

Check the rebuilt store against the input corpus before switching the
configured path. Keep the previous database until the first successful
tracker run on wHash. The rebuild reads post and wiki records from
`ssab.db`.
