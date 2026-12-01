# sigmatch — Go perceptual-hash matcher

Built to the confirmed project design. One Go
binary owns a SQLite store of 64×64 RGB perceptual signatures for
**all** images in the Stella Sora pipelines; Python keeps
orchestration and wiki work and calls this for matching.

This README describes the matcher as it exists today. The refactor
brief at the repository root (`2026-11-30-dec2-handoff-refactor.md`)
is the authority for planned work; where the two conflict, the brief
wins.

## Toolchain

Go was not installed on this machine. Go 1.23.4 (linux/amd64) was
installed into the workspace so it survives VM replacements:

    /path/to/tools/go/bin/go     (GOPATH/GOCACHE also under /path/to/tools/)

Rebuild:

    cd /path/to/ssab/tools/sigmatch
    PATH=/path/to/tools/go/bin:$PATH GOPATH=/path/to/tools/gopath \
    GOCACHE=/path/to/tools/gocache CGO_ENABLED=1 go build -o sigmatch .

Dependencies: github.com/mattn/go-sqlite3 (cgo), golang.org/x/image.

## Store

`/path/to/ssab/data/signatures.db` (SQLite, WAL).
Per image: 64×64 RGB signature blob, 64×64 grayscale blob, an 8×8
grayscale block-average stored for narrowing, mean-luminance index
column, and metadata (corpus, post/file id, image index, kind,
timestamp, source URL/path, dimensions). Indexes on (corpus, ts_ms),
(post_id), (lum). Narrowing = SQL prefilter on corpus + time window,
then a gray8 pass over survivors, then exact distance math in Go.

Corpora: X-EN / X-JP / X-KR (all pool JSON files), ODY-EN/JP/KR,
CN (Bilibili pool), wiki (the two pages' preview files), stickers
(local files under the stickers workspace: unpacked/, KR-packs/,
EN/, JP/, final/).

## Signatures and rules (ported 1:1 from the retired Python matcher)

- Still image: convert to RGB, resize to 64×64. Pillow 13's default
  resize is BICUBIC; sig.go implements PIL's own separable bicubic
  resample (Catmull-Rom kernel, support scaled by reduction,
  byte-rounded intermediate pass). Measured drift vs the recorded
  Python distances: mean 0.008, max 0.226 over 396 pairs.
- Distance: mean absolute difference over signature bytes.
- Shifted-grayscale distance: min over shifts dx,dy ∈ [−5,5] of the
  mean abs difference of the 64×64 grayscale images (PIL integer
  luma) — the geometry-tolerant check for recomposed JP/KR/CN pages.
- GIF: 8 evenly spaced frames, composited with premultiplied alpha
  (offsets + disposal honored, streamed — only sampled frames are
  kept), signature from premultiplied RGB at 64×64 per frame;
  GIF distances are min over frame pairs.
- Video: ffmpeg frame ~1 s in (poster fallback), still signature.
  Pool videos are ingested only when a recorded match file
  references the post (plus all wiki files) — the pools carry
  hundreds of unreferenced 25 MB video tweets.
- Acceptance (counterpart matching): candidates within ±72 h;
  best > 30 → simultaneity rescue only (|Δt| ≤ 3 h, best ≤ 45,
  margin ≥ 8, shifted-gray ≤ 38) else rejected; margin < 3 →
  ambiguous (the CN variant: only when best > 20); best ≤ 20 →
  high; 20 < best ≤ 30 → medium; none → missing.

Downloads go through curl into the posts cache under the Python
pipeline's own file names (img_*, wiki_*, vid_*, frame_*), reusing
the existing cache; nothing is written to /tmp.

## CLI

    sigmatch ingest [--posts] [--wiki] [--stickers] [--workers N]
    sigmatch match (--image PATH | --post ID [--index N])
                   [--corpus X-JP] [--around TS_MS] [--window-h 72] [--limit 5]
    sigmatch validate     # reproduce the recorded Python verdicts
    sigmatch cnmatch      # full CN match -> data/cn_match.json (gated on validate)
    sigmatch stats

Deterministic: same DB + same query = same output. Ingest is
idempotent (identity = corpus + post id + image index + kind).

## Validation result (2026-11-29)

396 recorded pairs from data/smp_match.json, data/odyssey_match.json
and the CN prep's partial data/cn_match.json: **396 agreements,
0 disagreements, 0 skipped.** The Python matcher was not run — it is
retired; its recorded verdicts are the ground truth here.

## Operational notes

- This cell has ~1.5 shared CPUs and a 6 GB shared memory cap.
  Ingest with `--workers 3`–`8` and `GOMEMLIMIT=3GiB`; very large
  images (5200×7300 CN strips, long-strip manga) peak ~400 MB each
  across decode/convert buffers.
- Two pool JPEGs arrived truncated from twimg on first pass
  ("short Huffman data" / "too many coefficients"); deleting the
  cache file and re-running ingest fixed them. Ingest reports any
  such failures by post id.
- 10 odyssey wiki URLs in data/odyssey_files.json are stale
  (pre-pilot renames; the old static paths return a text 404). The
  current files were resolved via the API into
  data/wiki_extra_files.json, which ingest also reads. Three EN
  posts the Python matcher had fetched directly (never pooled) are
  in data/smp_posts_direct_EN.json, likewise ingested.
