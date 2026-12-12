# Data directory

Internal reference; pipeline runners skip it. Jobs:
[migrate](#migrate-a-data-directory),
[rebuild signatures](#rebuild-the-signature-database).

Download the Git LFS databases after cloning.

```bash
git lfs pull
```

*   `ssab.db`. Python-written posts, matches, tracker
    state, and records. Schema: `../core/storage.py`.
*   `signatures.db`. Go-written wHash fingerprints.
    See [sigmatch](../tools/sigmatch/README.md).
*   Plans and reports. JSON files here: `*_plan.json`
    and `*_report.json`.
*   `SSAB_DATA`. Directory override set in environment
    or `.env`; Python and Go read it.
*   `SSAB_SIGNATURE_DB`. Go file override.

## `ssab.db`: posts, matches, tracker state

*   Posts. Ordered by source, including duplicates and
    media, with extra values alongside, such as Bilibili
    backfill details.
*   Matches. Rows, language decisions, problems, and
    uncommon fields. Identity: `(corpus, row_id,
    language)`. Deleting a row deletes its decisions.
*   Tracker. Progress, processed IDs, and run history.
    `tracker_runs` is append-only and never changed.
*   `records`. Everything else stored as JSON under old
    names until owning code moves it out.
*   Post identity. Service, account, post ID, and time.
    Differing copies: both kept.

`baseline/`: frozen first-import decisions for
comparison, not in `records`.

### Write rules

*   All-or-nothing. One write transaction at a time;
    Python and Go lock wait uses `busy_timeout_ms` from
    `sigmatch` settings. Failure saves nothing.
*   Small updates. Changed groups only; unchanged
    posts reused; media updates only when ordered URLs
    change. Tracker adds processed IDs and never deletes
    another run's IDs.
*   Don't run two writers on one database at once.

## Old JSON names

Valid `ssab.db` names with no separate copies.

*   `smp_posts_*.json`, `odyssey_posts.json`,
    `cn_posts_bilibili.json`. Collected posts, order,
    duplicates, search that found them, times, and ordered
    media URLs.
*   `smp_posts_timeline_*.json.cursor`,
    `cn_posts_bilibili.meta.json`. Paging progress and
    Bilibili backfill details. Saved with posts in one
    transaction.
*   `smp_rows.json`, `odyssey_rows.json`. Wiki rows and
    linked posts.
*   `smp_files.json`, `odyssey_files.json`,
    `wiki_extra_files.json`, `smp_wiki_evidence.json`.
    Wiki files, source URLs, and match evidence.
*   `smp_match.json`, `odyssey_match.json`,
    `cn_match.json`. Match rows, decisions, uncommon
    fields, and problems.
*   `cn_match_prep_partial.json`. Interrupted-run
    resume backup stored in `records`.
*   `tracker_state.json`, `tracker_report.json`.
    Processed IDs, progress, run history, and latest report.
    Final save includes updated Social Media
    Posts, Stella Odyssey rows, and matches.
    No-wiki-change runs save reports and may refresh
    posts.

## Migrate a data directory

Already migrated here; skip this. Run once, only
for old-JSON directories.

Before starting:

*   Download Git LFS files.
*   Stop database writers.
*   Back up JSON and keep it until the import is checked.

The command replaces matching records and posts while
keeping baseline decisions. Omit `--replace-current` to import
only what is missing.

Migrate from the repository root.

```bash
uv run -m core.migrate_storage --replace-current
```

Source JSON stays. Plans, one-off reports, and
`stickers_inventory.json` remain JSON. Settings and edit
summaries remain YAML.

Interrupted Bilibili backfill or custom metadata? Reuse
the same `--meta-out`; next save stores it with posts.

## Signatures in `signatures.db`

`sigmatch ingest` writes to it, while `match`, `validate`,
`cnmatch`, and `stats` read from it. Schema:
`../tools/sigmatch/store.go`.

*   WAL mode. Readers do not block a writer.
*   Schema version. Stored in `store_metadata` with hash
    algorithm; currently 2.
*   Row identity. `(corpus, post_id, image_index,
    kind)`. `kind` is `image`, `gif`, or `video`. `post_id`
    is the post ID or file name.
*   `hash_size`. Square grid side. Default is 16
    for a 256-bit hash.
*   `hash`. Packed row-major, most-significant bit
    first. Video uses one frame; GIF uses the first frame.
*   `frame_hashes`. GIF uses eight composited frames,
    packed in order.
*   Haar deviations. Sub-grid images are enlarged, and
    `|coefficient| < 1e-12` becomes zero before
    thresholding.

## Rebuild the signature database

Fresh `signatures.db` from original media; reads
`ssab.db`. Ensure sticker tree and media caches are where
step 3 finds them. Ordered steps, same terminal and
repository root; step 2 sets the variable steps 3–4 need.

Step 1 of 4. Build the matcher.

```bash
(cd tools/sigmatch && go build -o sigmatch .)
```

Step 2 of 4. Point the matcher at the new file.

```bash
export SSAB_SIGNATURE_DB="$PWD/data/signatures-whash.db"
```

Step 3 of 4. Fill the new database.

```bash
tools/sigmatch/sigmatch ingest
```

Step 4 of 4. Check its contents.

```bash
tools/sigmatch/sigmatch stats
```

Check the new database against your media before use.
Keep the old database until the tracker succeeds on
the new one.
