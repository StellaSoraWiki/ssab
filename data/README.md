# Data directory

This guide is for maintainers. If you only run the pipelines,
you can skip it. It explains what's stored in this directory
and how to do two jobs:

*   Migrate an older data directory to the current format.
*   Rebuild the signature database from the original media.

Two SQLite databases live here, tracked with Git LFS (Large
File Storage). After you clone the repository, download them.

```bash
git lfs pull
```

To use a different data directory, set `SSAB_DATA`. Python and
Go read that setting from the environment or from the
repository's local `.env` file.

## What's in `ssab.db`

Python writes this database. It holds:

*   The collected posts, grouped by source. `pool_posts`,
    `pool_memberships`, and `post_media` store the posts in
    order, duplicates included, along with their media.
    `pool_metadata` stores extra values, such as Bilibili
    backfill details.
*   The match results. `match_rows` stores each row,
    `match_verdicts` the decision for each language that's
    present, `match_exceptions` the problems, and
    `match_metadata` the uncommon fields, including whether
    a problem list was present. A row is identified by
    `(corpus, row_id, language)`, and deleting a row deletes
    its decisions too.
*   The tracker's progress. `tracker_values`,
    `tracker_processed_ids`, and `tracker_runs` record how
    far the tracker has got. Rows in `tracker_runs` are only
    ever added, never changed.
*   Everything else, in one table, until the code that owns
    it moves it somewhere of its own:

```sql
CREATE TABLE records (
    name TEXT PRIMARY KEY NOT NULL,
    payload TEXT NOT NULL CHECK (json_valid(payload))
) WITHOUT ROWID;
```

A post is identified by its service, account, post ID, and
time. If two copies of a post differ, ssab keeps both.
Indexes cover that identity, account and time, post ID, and
group membership.

You can still refer to this data by its old JSON file names,
but ssab doesn't store separate copies under those names:

*   **`smp_posts_*.json`, `odyssey_posts.json`,
    `cn_posts_bilibili.json`** are the collected posts, with
    their source order, duplicates, the search that found
    them, their times, and their image and video URLs in
    order.
*   **`smp_posts_timeline_*.json.cursor` and
    `cn_posts_bilibili.meta.json`** record how far timeline
    paging has got, along with the Bilibili backfill details.
    ssab saves them together with the posts, in one
    transaction.
*   **`smp_rows.json` and `odyssey_rows.json`** are the wiki
    table rows and the posts linked to them.
*   **`smp_files.json`, `odyssey_files.json`,
    `wiki_extra_files.json`, and `smp_wiki_evidence.json`**
    are the file lists, source URLs, and match evidence from
    the wiki.
*   **`smp_match.json`, `odyssey_match.json`, and
    `cn_match.json`** are the match rows, language decisions,
    uncommon fields, and problems.
*   **`cn_match_prep_partial.json`** is a backup, kept in
    `records`, that lets you resume an interrupted run.
*   **`tracker_state.json` and `tracker_report.json`** hold
    the processed IDs, how far each source has got, the run
    history, and the latest report. When a run finishes, its
    final save also includes the updated Social Media Posts
    and Stella Odyssey rows and matches. Even a run that
    changes nothing on the wiki saves its report, and it can
    still refresh the collected posts.

The baseline matches live under `baseline/`
(`smp_match.json`, `odyssey_match.json`, `cn_match.json`).
They're the decisions from when the data was first imported,
kept unchanged so you can compare the matcher's current
decisions against them. Match snapshots aren't stored in
`records`.

Writes are all-or-nothing. SQLite runs one write transaction
at a time, and Python and Go wait for a lock for up to
`busy_timeout_ms`, which you set in the `sigmatch` settings.
If a transaction fails, none of its changes are saved. When
ssab saves posts, it updates the groups that changed, reuses
the posts that didn't, and updates media only when the
ordered URLs change. The tracker adds the IDs it processed
without deleting IDs that another run found.

Don't run two programs that write to the same database at the
same time.

## Migrate a data directory

Run this once to upgrade a data directory that still keeps
its current state in the old JSON files. The repository
already contains migrated records in `ssab.db`, so you may
not need to run it at all.

Before you start:

*   Download the directory's Git LFS files.
*   Stop anything that writes to the databases.
*   Back up your JSON files. Keep the backup until you've
    checked the import.

The command replaces the matching current records and
collected posts, but it keeps your existing baseline
decisions. If you'd rather import only what's missing, leave
out `--replace-current`.

Migrate the directory from the repository root.

```bash
uv run -m core.migrate_storage --replace-current
```

Your source JSON files stay where they are, and so do the
plans, one-off reports, and `stickers_inventory.json`, which
remain JSON. Settings and edit summaries remain YAML.

If you interrupted a Bilibili backfill that used a custom
metadata file, resume it with the same `--meta-out` value you
started with. The next save stores that metadata with the
posts.

## What's in `signatures.db`

Go writes this database. It holds image fingerprints:
wavelet hashes, called wHash, that let the matcher tell
whether two images show the same picture. Running
`sigmatch ingest` writes them, and the `match`, `validate`,
`cnmatch`, and `stats` commands read them. To use a different
file, set `SSAB_SIGNATURE_DB`.

The database uses WAL (write-ahead logging) mode, so readers
don't block a writer. `store_metadata` records the schema
version (currently 2) and the hash algorithm.

Each row in `whash_images` describes one image, identified by
`(corpus, post_id, image_index, kind)`:

*   **`id`** is the row number.
*   **`kind`** is `image`, `gif`, or `video`.
*   **`post_id`** is a post ID or a file name.
*   **`image_index`** says which image in the post this is,
    counting from zero.
*   **`ts_ms`** is the post time in Unix milliseconds, if
    ssab knows it.
*   **`source`** is the URL or local path the image came
    from.
*   **`width` and `height`** are the image's original size.
*   **`hash_size`** is the side of the square hash grid. It
    defaults to 16, which gives a 256-bit hash.

Two columns hold the fingerprints themselves:

*   **`hash`** holds the packed bits, row by row, most
    significant bit first. For a video, it's the hash of one
    frame. For a GIF, it's the hash of the first frame.
*   **`frame_hashes`** holds, for GIFs, the packed hashes of
    eight composited frames, in frame order.

Indexes cover `(corpus, ts_ms)` and `post_id`. To compare two
images, the matcher counts the bits that differ between
their hashes (the Hamming distance). For GIFs, it averages
that count over the aligned frames.

The hash follows the Haar wHash reference, with two changes:
ssab enlarges images that are smaller than the hash grid, and
it treats coefficients whose absolute value is below `1e-12`
as zero before thresholding.

## Rebuild the signature database

Follow these steps when you want a fresh `signatures.db`
built from the original media. The rebuild reads the post and
wiki records from `ssab.db`.

Before you start, make sure the sticker tree and media caches
are where step 3 can find them. Run all four steps in order,
in the same terminal, from the repository root. Step 2 sets
an environment variable that steps 3 and 4 need.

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

Check the rebuilt database against your media before you
point ssab at it. Keep the old database until the tracker has
run successfully using the new one.
