# sigmatch — Go perceptual-hash matcher

The Go command scores media with wavelet hashes (wHash) and stores hashes
in SQLite for offline matching. Python calls the scorer during tracker runs
and manages wiki operations.

## Toolchain

Build with Go 1.23 or later and CGO enabled:

    go build -o sigmatch .

Dependencies: github.com/mattn/go-sqlite3 (cgo), golang.org/x/image.

## Store

The store is a SQLite database in WAL mode. Matching narrows candidates
by corpus and time window, then scans the hashes for exact Hamming
distances. See the [signature database schema](../../data/README.md#matcher-signatures-in-signaturesdb)
for the stored format and rebuild procedure.

Corpora: X-EN / X-JP / X-KR (post pools in `ssab.db`), ODY-EN/JP/KR,
CN (Bilibili pool), wiki (page preview files), and sticker inventory
files.

## CLI

    sigmatch ingest [--posts] [--wiki] [--stickers] [--workers N]
    sigmatch match (--image PATH | --post ID [--index N])
                   [--corpus X-JP] [--around TS_MS] [--window-h 72] [--limit 5]
    sigmatch validate     # reproduce the recorded Python verdicts
    sigmatch cnmatch      # full CN match -> ssab.db (gated on validate)
    sigmatch stats
    sigmatch score --hash-size N < input.json
    sigmatch calibrate --media-dir DIR [--manifest FILE] [--report FILE]

`score` reads one JSON object with a local `reference` path and an ordered
`candidates` array of `id` and `path` objects. It returns the hash size and
one `id` and `distance` object per candidate in the same order. The caller
applies the match rules.

`calibrate` runs offline. It reads the preserved
verdicts from `ssab.db`, the sticker inventory from `data/`, and media only
from the supplied local directory or explicit JSON manifest. It never
downloads media or opens `signatures.db`. The manifest is a JSON object whose
keys are source URLs, inventory filenames, or recorded post IDs and whose
values are local paths. The report keeps missing and unresolved verdict cases
explicit, and exits nonzero unless one hash size passes every corpus with
positive and negative coverage, zero false positives, and zero lost confirmed
matches. It reports false positives and lost matches at the best available
threshold when a corpus has no clean separation. Hash sizes 8, 16, and 32 are
evaluated independently; the GIF slice uses its own threshold. Sticker
positives come from language counterparts, and a bounded sample across
inventory groups supplies different-artwork pairs.
Animated GIF inputs are composited locally, sampled at eight evenly spaced
frame indices, and compared by mean Hamming distance across aligned samples.

The same database and query produce the same output. Ingest is idempotent;
record identity is corpus, post ID, image index, and kind.

## Validation

Run `sigmatch validate` to compare the production matcher against the
preserved SMP, Odyssey, and CN verdicts. The report includes agreements,
disagreements, and skipped pairs.

## Operational notes

- Very large images (5200×7300 CN strips and long-strip manga) can use
  about 400 MB across decode and conversion buffers. Limit worker count
  and set `GOMEMLIMIT` when memory is constrained.
- Truncated pool JPEGs can be removed from the cache and fetched again.
  Ingest reports decode failures by post ID.
- Ingest reads the extra wiki file inventory for replacement URLs and
  the direct SMP English pool for individually fetched posts.
