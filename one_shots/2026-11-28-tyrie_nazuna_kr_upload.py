# SPDX-License-Identifier: CC0-1.0

"""Upload Tyrie KR (16 files) + Nazuna KR (13 files).

Separate entry point, same rules as pack2_special_upload.py: every file is
born compliant, summaries come only from edit-summaries.yaml, existing
files are skipped, and the pack categories are purged at the end (batched).

The KR -> EN mapping is tyrie-nazuna-kr-match.json (pixel-matched and
verified: every matched pair scores distance 0 with matching numbering.
This script reads it as its only plan source, so a re-run plans the
same 29 uploads and skips the ones already there. Nazuna KR 8/13/15 are
not in the plan: no local KR or JP file matches them.

Usage: python3 tyrie_nazuna_kr_upload.py [--dry-run]
"""

import json, os, sys

os.chdir(".")
from core.wiki import load_summaries
import pywikibot

WORK = "."
MATCH = json.load(open(f"{WORK}/tyrie-nazuna-kr-match.json", encoding="utf-8"))
CATS = ["Pack Tyrie stickers", "Pack Nazuna stickers"]


def build_plan():
    items = []
    for row in MATCH["rows"]:
        if not row["matched"]:
            continue
        pack = row["pack"]
        n = row["en"]
        text = (
            MATCH["page_text_kr_tyrie"]
            if pack == "Tyrie"
            else MATCH["page_text_kr_nazuna"]
        )
        items.append(
            {
                "title": f"Sticker KR Pack {pack} {n}.gif",
                "source": f"{WORK}/{row['kr_source']}",
                "text": text,
            }
        )
    for it in items:
        assert os.path.getsize(it["source"]) > 0, it["source"]
    return items


def purge_categories(site):
    for cat_name in CATS:
        cat = pywikibot.Category(site, f"Category:{cat_name}")
        titles = [p.title() for p in cat.members(member_type="file")]
        for i in range(0, len(titles), 50):
            req = site.simple_request(
                action="purge", titles="|".join(titles[i : i + 50])
            )
            req.submit()
        print(f"purged {len(titles)} pages in Category:{cat_name} (batched)")


def main():
    dry = "--dry-run" in sys.argv
    items = build_plan()
    for it in items:
        print(("DRY " if dry else "") + it["title"], "<-", it["source"])
    print(f"{len(items)} files planned")
    if dry:
        return
    summaries = load_summaries()
    site = pywikibot.Site("en", "stellasora")
    site.login()
    for cat_name in CATS:
        cat = pywikibot.Page(site, f"Category:{cat_name}")
        assert (
            cat.exists()
        ), f"Category:{cat_name} is missing; cannot continue"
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
    purge_categories(site)


if __name__ == "__main__":
    main()
