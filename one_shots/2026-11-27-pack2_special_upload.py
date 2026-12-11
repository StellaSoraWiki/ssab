# SPDX-License-Identifier: CC0-1.0

"""Upload Pack 2 Special Edition JP + KR (32 files).

Separate entry point, same rules as upload_main.py: every file is born
compliant, summaries come only from edit-summaries.yaml, existing files
are skipped, and the pack category is purged at the end (batched).

The JP/KR -> EN mapping is pack2-special-match.json. This script reads it
as its only plan source, so
a re-run plans the same 32 uploads and skips the ones already there.

Usage: python3 pack2_special_upload.py [--dry-run]
"""

import glob, json, os, sys, zipfile

os.chdir(".")
from core.wiki import load_summaries
import pywikibot

WORK = "."
MATCH = json.load(open(f"{WORK}/pack2-special-match.json", encoding="utf-8"))
JP_DIR = f"{WORK}/unpacked/pack2special/jp"
KR_DIR = f"{WORK}/KR-packs/2025-11-26"
CAT = "Pack 2 Special Edition stickers"


def ensure_jp():
    if glob.glob(f"{JP_DIR}/**/*.png", recursive=True):
        return
    os.makedirs(JP_DIR, exist_ok=True)
    z = zipfile.ZipFile(f"{WORK}/JP-fankit/第4弾.zip")
    for n in z.namelist():
        if "シャロ" in n and n.endswith(".png"):
            z.extract(n, JP_DIR)


def jp_src(num):
    hits = glob.glob(f"{JP_DIR}/**/*_{num}.png", recursive=True)
    assert len(hits) == 1, (num, hits)
    return hits[0]


def build_plan():
    items = []
    for row in MATCH["rows"]:
        n = row["en"]
        items.append(
            {
                "title": f"Sticker JP Pack 2 Special Edition {n}.png",
                "source": jp_src(row["jp_num"]),
                "text": MATCH["page_text_jp"],
            }
        )
        items.append(
            {
                "title": f"Sticker KR Pack 2 Special Edition {n}.png",
                "source": f"{KR_DIR}/{row['kr_file']}",
                "text": MATCH["page_text_kr"],
            }
        )
    for it in items:
        assert os.path.getsize(it["source"]) > 0, it["source"]
    return items


def purge_category(site):
    cat = pywikibot.Category(site, f"Category:{CAT}")
    titles = [p.title() for p in cat.members(member_type="file")]
    for i in range(0, len(titles), 50):
        req = site.simple_request(action="purge", titles="|".join(titles[i : i + 50]))
        req.submit()
    print(f"purged {len(titles)} pages in Category:{CAT} (batched)")


def main():
    dry = "--dry-run" in sys.argv
    ensure_jp()
    items = build_plan()
    for it in items:
        print(("DRY " if dry else "") + it["title"], "<-", it["source"])
    if dry:
        return
    summaries = load_summaries()
    site = pywikibot.Site("en", "stellasora")
    site.login()
    cat = pywikibot.Page(site, f"Category:{CAT}")
    assert cat.exists(), f"Category:{CAT} is missing; cannot continue"
    for it in items:
        page = pywikibot.FilePage(site, "File:" + it["title"])
        if page.exists():
            print("skip (exists):", it["title"])
            continue
        page.upload(
            it["source"],
            comment=summaries["file_upload"],
            text=it["text"],
            ignore_warnings=True,
        )
        print("uploaded:", it["title"])
    purge_category(site)


if __name__ == "__main__":
    main()
