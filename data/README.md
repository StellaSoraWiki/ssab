# Data directory

This page is for maintainers. If you only run the pipelines,
you don't need it. It explains what's stored here and covers
two jobs:

*   Migrate an older data directory to the current format.
*   Rebuild the signature database from the original media.

Two SQLite databases live here. Git LFS (Large File Storage)
tracks them, so run `git lfs pull` after cloning. To use a
different data directory, set `SSAB_DATA`. Python and Go read
that setting from the environment or from the repository's
local `.env` file.

## What's in `ssab.db`

Python owns this database. It stores:

*   Collected posts, grouped by source. `pool_posts`,
    `pool_memberships`, and `post_media` keep the posts, their
    order and duplicates, and their media. `pool_metadata`
    keeps extra values, such as Bilibili backfill details.
*   Match results. `match_rows` stores each row,
    `match_verdicts` stores the decision for each language
    that's present, `match_exceptions` stores the problems,
    and `match_metadata` keeps uncommon fields and whether a
    problem list was present. A row is identified by
    `(corpus, row_id, language)`. Deleting a row deletes its
    decisions too.
*   Tracker progress. `tracker_values`,
    `tracker_processed_ids`, and `tracker_runs` record where
    the tracker got to. Run rows are only ever added.
*   Everything else, in one table until its owner moves it:

```sql
CREATE TABLE records (
    name TEXT PRIMARY KEY NOT NULL,
    payload TEXT NOT NULL CHECK (json_valid(payload))
) WITHOUT ROWID;
```

A post's identity is its service, account, post ID, and time.
If two copies of a post differ, both stay. Indexes cover
identity, account and time, post ID, and group membership.

Some old JSON file names still work as names for this data.
They aren't stored as separate snapshots:

*   **`smp_posts_*.json`, `odyssey_posts.json`,
    `cn_posts_bilibili.json`**. The collected posts, with
    source order, duplicates, the search that found them,
    times, and image and video URLs in order.
*   **`smp_posts_timeline_*.json.cursor`,
    `cn_posts_bilibili.meta.json`**. Where timeline paging got
    to, and Bilibili backfill details. These save together
    with the posts, in one transaction.
*   **`smp_rows.json`, `odyssey_rows.json`**. Wiki table rows
    and the posts linked to them.
*   **`smp_files.json`, `odyssey_files.json`,
    `wiki_extra_files.json`, `smp_wiki_evidence.json`**. File
    lists, source URLs, and match evidence from the wiki.
*   **`smp_match.json`, `odyssey_match.json`,
    `cn_match.json`**. Match rows, language decisions,
    uncommon fields, and problems.
*   **`cn_match_prep_partial.json`**. A backup you can resume
    from, kept in `records`.
*   **`tracker_state.json`, `tracker_report.json`**. Processed
    IDs, how far each source got, run history, and the latest
    report. The final save of a run includes the updated
    Social Media Posts and Stella Odyssey rows and matches. A
    run that changes nothing on the wiki still saves its
    report and can refresh the collected posts.

Baseline matches live under `baseline/` (`smp_match.json`,
`odyssey_match.json`, `cn_match.json`). They're the decisions
from when the data was first imported, kept unchanged so you
can compare the matcher against them. Match snapshots aren't
stored in `records`.

Writes are all-or-nothing. SQLite runs one write transaction
at a time, and Python and Go wait for locks for
`busy_timeout_ms`, set in the `sigmatch` settings. If a
transaction fails, none of it saves. Saving posts updates
changed groups, reuses unchanged posts, and updates media
only when the ordered URLs change. The tracker adds processed
IDs without deleting IDs another run found.

Run only one writer per dataset at a time.

## Migrate a data directory

Do this once, when you're upgrading a data directory that
still has the old JSON files as its current state. The
repository already ships migrated records in `ssab.db`, so
you may not need this at all.

Before you start:

*   Download the directory's Git LFS files.
*   Stop anything that writes to the databases.
*   Back up your JSON files. Keep the backup until you've
    checked the import.

The command replaces matching current records and collected
posts, and keeps existing baseline decisions. If you'd rather
import only what's missing, leave out `--replace-current`.

Step 1 of 1. Migrate the directory, from the repository root.

```bash
uv run -m core.migrate_storage --replace-current
```

Your source JSON files stay where they are. Plans, one-off
reports, and `stickers_inventory.json` stay as JSON. Settings
and edit summaries stay as YAML.

If you interrupted a Bilibili backfill that used a custom
metadata file, resume it with its original `--meta-out` value.
The next save stores that metadata with the posts.

## What's in `signatures.db`

Go owns this database. It stores image fingerprints: wavelet
hashes, called wHash, that let the matcher tell whether two
images show the same picture. `sigmatch ingest` writes them.
`match`, `validate`, `cnmatch`, and `stats` read them. To use
a different file, set `SSAB_SIGNATURE_DB`.

The database uses WAL (write-ahead logging) mode, so readers
don't block the writer. Schema version 2 records the version
and hash algorithm in `store_metadata`.

Each row in `whash_images` is one image, identified by
`(corpus, post_id, image_index, kind)`:

*   **`id`**. The row number.
*   **`kind`**. `image`, `gif`, or `video`.
*   **`post_id`**. A post ID or a file name.
*   **`image_index`**. Which image in the post, counting from
    zero.
*   **`ts_ms`**. The post time in Unix milliseconds, if known.
*   **`source`**. The URL or local path the image came from.
*   **`width` and `height`**. The original size.
*   **`hash_size`**. The side of the square hash grid. The
    default is 16, which gives a 256-bit hash.

The fingerprints themselves:

*   **`hash`**. The packed bits, row by row, most significant
    bit first. A video contributes one frame. A GIF stores
    its first frame here.
*   **`frame_hashes`**. For GIFs, eight packed hashes of
    composited frames, in frame order.

Indexes cover `(corpus, ts_ms)` and `post_id`. To compare two
images, the matcher counts the bits that differ (the Hamming
distance) and averages the aligned frames for GIFs.

The hash follows the Haar wHash reference, with two changes.
It enlarges images smaller than the hash grid, and it treats
coefficients smaller than `1e-12` as zero before
thresholding.

## Rebuild the signature database

Do this when you want a fresh `signatures.db` built from the
original media. The rebuild reads post and wiki records from
`ssab.db`.

Before you start, make sure the sticker tree and media caches
are where the ingest step can find them. Run all four steps in
order, in the same terminal, from the repository root. Step 2
sets an environment variable that steps 3 and 4 rely on.

Step 1 of 4. Build the matcher.

```bash
(cd tools/sigmatch && go build -o sigmatch .)
```

Step 2 of 4. Point the matcher at the new database file.

```bash
export SSAB_SIGNATURE_DB="$PWD/data/signatures-whash.db"
```

Step 3 of 4. Fill the new database from the original media.

```bash
tools/sigmatch/sigmatch ingest
```

Step 4 of 4. Check what the new database contains.

```bash
tools/sigmatch/sigmatch stats
```

Compare the rebuilt database against your media before you
switch the configured path to it. Keep the old database until
the tracker has run successfully on the new one.
