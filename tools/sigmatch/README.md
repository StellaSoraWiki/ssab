# sigmatch: Go wHash matcher

Go scorer/store for wHash fingerprints in SQLite.
Python calls it in tracker runs, manages wiki work.

## Build

Root [setup](../../README.md#set-up-ssab) builds it.
Go version/dependencies: `go.mod`. CGO must be enabled.

Build the matcher.

```bash
go build -o sigmatch .
```

## Commands

Synopsis only; not runnable as shown.

```text
sigmatch ingest [--posts] [--wiki] [--stickers] [--workers N]  # default: all
sigmatch match (--image PATH | --post ID [--index N])
               [--corpus X-JP] [--around TS_MS] [--window-h 72] [--limit 5]
sigmatch validate     # reproduce the recorded Python verdicts
sigmatch cnmatch      # full CN match -> ssab.db (gated on validate)
sigmatch stats
sigmatch score --hash-size N < input.json
sigmatch calibrate --media-dir DIR [--manifest FILE] [--report FILE]
```

*   `match`. Narrows by corpus/time window, scans
    hashes for exact Hamming distances.
*   `validate`. Production matcher vs preserved SMP/
    Odyssey/CN verdicts: agreements, disagreements,
    skipped pairs.
*   `cnmatch`. Refused unless validation passes.
*   Corpora. See `ingest.go`.
*   Store. [Signatures in
    `signatures.db`](../../data/README.md#signatures-in-signaturesdb),
    plus rebuild procedure.

Deterministic; ingest idempotent. Identity: corpus,
post ID, image index, kind.

## Score contract

*   Input. JSON: local `reference`; ordered
    `candidates` (`id`, `path`).
*   Output. Hash size; `id`/`distance` per candidate,
    same order.
*   Rules. Caller, not `score`, applies match rules.

## Calibrate offline

*   Inputs. `ssab.db` verdicts, `data/` sticker
    inventory; media only via `--media-dir`/`--manifest`.
*   Never downloads media or opens `signatures.db`.
*   Manifest. JSON: source URL/inventory filename/
    post ID → local path.
*   Pass. One hash size passes every corpus:
    positive/negative coverage, no missing/unresolved,
    zero false positives, zero lost confirmed matches.
*   Failure. Nonzero exit unless pass holds.
    Missing/unresolved stay explicit in report; if no
    clean separation, reports false positives/lost
    matches at best threshold.
*   Hash sizes. 8/16/32 independently; GIF slice has
    own threshold.
*   Sticker pairs. Positives: language counterparts.
    Different-artwork: bounded cross-inventory-group
    sample.
*   GIFs. Composited; eight evenly spaced frames;
    mean Hamming distance across aligned samples.

## Operational notes

*   Memory. Huge images (5200×7300 strips): ~400 MB
    buffers. Memory constrained? Limit workers, set
    `GOMEMLIMIT`.
*   Truncated JPEGs. Delete from cache, refetch;
    decode failures reported by post ID.
*   Ingest sources. Reads extra wiki inventory
    (replacement URLs) and direct SMP English pool
    (individually fetched posts).
