#!/usr/bin/env python3
# SPDX-License-Identifier: CC0-1.0

"""Re-upload banner covers that are lower resolution than the source.

Every banner cover on the wiki should be the native image from the
official news post. This sweep matches each wiki banner file against
the content images of the dumped English news posts with the wHash
engine. A confident match whose dimensions exceed the wiki file's
marks the file for re-upload at native resolution. Files that match
at equal or lower resolution are left alone, and files with no
confident match are reported instead of guessed.

Run the news dump first so the post store is populated. Dry run by
default; pass --apply to write. Apply mode needs the
banner_file_upload summary in edit-summaries.yaml.
"""

import argparse
import hashlib
import os
import sys
import tempfile
from pathlib import Path

from PIL import Image

from pipelines.news import baseline, store
from core.config import ROOT, load_flags
from core.http import curl_bytes
from core.sigmatch import score_candidates
from core.wiki import api_get, load_summaries, login_wiki, wiki_client

_COMMON = load_flags("core/common")
_SIGMATCH = load_flags("core/sigmatch")
SUMMARY_KEY = "banner_file_upload"
BINARY = os.getenv("SSAB_SIGMATCH_BINARY") or (
    ROOT / "tools" / "sigmatch" / "sigmatch"
)
WORK = ROOT / "cache" / "news-covers"


def _download(url, directory):
    """Download one URL into a directory keyed by its hash."""
    name = hashlib.sha256(url.encode("utf-8")).hexdigest()[:24]
    suffix = os.path.splitext(url.split("?")[0])[1] or ".bin"
    path = directory / (name + suffix)
    if not (path.exists() and path.stat().st_size > 0):
        path.write_bytes(curl_bytes(url))
    return path


def _size(path):
    with Image.open(path) as image:
        return image.size


def _aspect(size):
    width, height = size
    return width / height if height else 0.0


def wiki_banner_files():
    """Map each banner file name to its wiki dimensions and URL."""
    pages = baseline.load_baseline()
    names = sorted(
        {data["image"] for data in pages.values() if data.get("image")}
    )
    files = {}
    size = _COMMON["wiki_batch_size"]
    for i in range(0, len(names), size):
        batch = names[i:i + size]
        data = api_get(
            {
                "action": "query",
                "titles": "|".join(f"File:{name}" for name in batch),
                "prop": "imageinfo",
                "iiprop": "url|size",
            }
        )
        for page in data["query"]["pages"]:
            info = (page.get("imageinfo") or [{}])[0]
            if "width" in info:
                files[page["title"][len("File:"):]] = info
    return files


def news_images():
    """Distinct content image URLs from the dumped English posts."""
    from pipelines.news.parse import content_blocks

    urls = []
    seen = set()
    for post in store.load_posts():
        if post["language"] != "en":
            continue
        for kind, value in content_blocks(post["content_html"]):
            if (
                kind == "image"
                and value.startswith(("http://", "https://"))
                and value not in seen
            ):
                seen.add(value)
                urls.append(value)
    return urls


def _average_hash(path):
    """A 256-bit average hash, used only to shortlist candidates.

    The wHash engine makes every acceptance decision; this hash just
    keeps the engine's work small by naming the handful of plausible
    matches for each wiki file.
    """
    with Image.open(path) as image:
        small = image.convert("L").resize((16, 16), Image.LANCZOS)
        pixels = list(small.getdata())
    mean = sum(pixels) / len(pixels)
    value = 0
    for pixel in pixels:
        value = (value << 1) | (1 if pixel >= mean else 0)
    return value


def plan_upgrades(files, candidates):
    """Match wiki files to news images and classify each file.

    candidates is a list of (url, path, size). Returns one entry per
    wiki file: (name, verdict, detail, url) where verdict is
    "upgrade", "clean", or "report" and url is the matched news
    image for an upgrade.
    """
    high = _SIGMATCH["match"]["high"]
    margin = _SIGMATCH["match"]["margin"]
    hash_size = _SIGMATCH["hash_size"]
    hashed = [
        (url, path, size, _average_hash(path))
        for url, path, size in candidates
    ]
    results = []
    with tempfile.TemporaryDirectory() as tmp:
        for name in sorted(files):
            info = files[name]
            wiki_size = (info["width"], info["height"])
            local = _download(info["url"], Path(tmp))
            reference = _average_hash(local)
            ranked = sorted(
                (
                    (reference ^ value).bit_count(),
                    url,
                    path,
                )
                for url, path, size, value in hashed
                if abs(_aspect(size) - _aspect(wiki_size)) < 0.02
            )
            pool = [
                {"id": url, "path": str(path)}
                for _, url, path in ranked[:12]
            ]
            if not pool:
                results.append((name, "report", "no candidate images", ""))
                continue
            scores = score_candidates(
                BINARY, hash_size, str(local), pool, timeout=900
            )
            scores.sort(key=lambda s: s["distance"])
            best = scores[0]
            second = scores[1]["distance"] if len(scores) > 1 else None
            matched = best["distance"] <= high and (
                second is None or second - best["distance"] >= margin
            )
            match_id = best["id"]
            if not matched and best["distance"] <= high and len(scores) > 1:
                # The same image is often hosted at several URLs, and
                # near-identical copies defeat the margin rule. Cluster
                # the candidates identical to the best score, let the
                # largest copy represent the cluster, and judge the
                # margin against the best outsider
                by_id = {c[0]: c for c in candidates}
                others = [
                    {"id": s["id"], "path": str(by_id[s["id"]][1])}
                    for s in scores[1:]
                ]
                versus = score_candidates(
                    BINARY,
                    hash_size,
                    str(by_id[best["id"]][1]),
                    others,
                    timeout=900,
                )
                cluster = {best["id"]} | {
                    s["id"] for s in versus if s["distance"] <= high
                }
                outsiders = [s for s in scores if s["id"] not in cluster]
                if (
                    not outsiders
                    or outsiders[0]["distance"] - best["distance"] >= margin
                ):
                    matched = True
                    match_id = max(
                        cluster, key=lambda url: by_id[url][2][0]
                    )
            if not matched:
                results.append(
                    (
                        name,
                        "report",
                        f"best distance {best['distance']:.0f} "
                        f"to {best['id']}",
                        "",
                    )
                )
                continue
            match = next(c for c in candidates if c[0] == match_id)
            if match[2][0] > wiki_size[0] and match[2][1] >= wiki_size[1]:
                results.append(
                    (
                        name,
                        "upgrade",
                        f"{wiki_size[0]}x{wiki_size[1]} -> "
                        f"{match[2][0]}x{match[2][1]}",
                        match[0],
                    )
                )
            else:
                results.append(
                    (
                        name,
                        "clean",
                        f"matches at {match[2][0]}x{match[2][1]}",
                        "",
                    )
                )
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--apply",
        action="store_true",
        help="write changes to the wiki (default is a dry run)",
    )
    args = parser.parse_args()
    os.chdir(ROOT)

    summaries = {}
    site = None
    if args.apply:
        summaries = load_summaries()
        if SUMMARY_KEY not in summaries:
            print(f"STOP: summary {SUMMARY_KEY!r} missing")
            return 1
        site = wiki_client().Site()
        login_wiki(site)

    WORK.mkdir(parents=True, exist_ok=True)
    candidates = []
    for url in news_images():
        try:
            path = _download(url, WORK)
            candidates.append((url, path, _size(path)))
        except Exception as error:
            print(f"REPORT candidate {url[:80]}: {error}")
    # The same image is often embedded in several posts; score it once
    unique = {}
    for url, path, size in candidates:
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        unique.setdefault(digest, (url, path, size))
    candidates = sorted(unique.values())
    print(f"{len(candidates)} news image candidate(s)")

    files = wiki_banner_files()
    print(f"{len(files)} wiki banner file(s)")
    results = plan_upgrades(files, candidates)

    upgrades = 0
    clean = 0
    reports = 0
    by_name = {url: path for url, path, _ in candidates}
    for name, verdict, detail, url in results:
        if verdict == "clean":
            clean += 1
            continue
        if verdict == "report":
            reports += 1
            print(f"REPORT {name}: {detail}")
            continue
        upgrades += 1
        if not args.apply:
            print(f"UPGRADE {name}: {detail} from {url}")
            continue
        page = wiki_client().FilePage(site, name)
        try:
            page.upload(
                str(by_name[url]),
                comment=summaries[SUMMARY_KEY],
                ignore_warnings=True,
            )
        except Exception as error:
            reports += 1
            upgrades -= 1
            print(f"REPORT {name}: upload failed: {error}")
            continue
        print(f"RE-UPLOADED {name}: {detail}")
    mode = "apply" if args.apply else "dry run"
    print(
        f"{mode}: {upgrades} upgrade(s), {clean} clean, "
        f"{reports} report(s), {len(files)} file(s) checked"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
