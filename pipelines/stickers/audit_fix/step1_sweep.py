# SPDX-License-Identifier: CC0-1.0

"""Step 1: inventory every sticker file on the wiki.

Sources:
- members of Category:Stickers
- every file whose name starts with "Sticker" (allimages prefix search),
  which catches uploads that never got the category.
Writes inventory.json: {title: {text, categories}}.
"""

import json, sys, os
from core.config import ROOT
from core.wiki import api_get
from core.config import load_flags

_COMMON = load_flags("core/common")
_FLAGS = load_flags("sources/stickers")


def category_files():
    titles, cont = [], {}
    while True:
        d = api_get(
            {
                "action": "query",
                "list": "categorymembers",
                "cmtitle": "Category:" + _FLAGS["category"],
                "cmtype": "file",
                "cmlimit": str(_COMMON["wiki_list_limit"]),
                **cont,
            }
        )
        titles += [m["title"] for m in d["query"]["categorymembers"]]
        if "continue" in d:
            cont = d["continue"]
        else:
            return titles


def prefix_files():
    titles, cont = [], {}
    while True:
        d = api_get(
            {
                "action": "query",
                "list": "allimages",
                "aiprefix": _FLAGS["audit_prefix"],
                "ailimit": str(_COMMON["wiki_list_limit"]),
                **cont,
            }
        )
        titles += [
            "File:" + m["name"].replace("_", " ") for m in d["query"]["allimages"]
        ]
        if "continue" in d:
            cont = d["continue"]
        else:
            return titles


def fetch_pages(titles):
    pages = {}
    for i in range(0, len(titles), _COMMON["wiki_batch_size"]):
        d = api_get(
            {
                "action": "query",
                "prop": "revisions|categories|imageinfo",
                "iiprop": "size",
                "rvprop": "content",
                "rvslots": "main",
                "cllimit": str(_COMMON["wiki_list_limit"]),
                "titles": "|".join(titles[i : i + _COMMON["wiki_batch_size"]]),
            }
        )
        for p in d.get("query", {}).get("pages", []):
            rev = (p.get("revisions") or [{}])[0]
            ii = (p.get("imageinfo") or [{}])[0]
            pages[p["title"]] = {
                "text": rev.get("slots", {}).get("main", {}).get("content", ""),
                "categories": [
                    c["title"].split(":", 1)[1] for c in p.get("categories", [])
                ],
                "width": ii.get("width", 0),
                "height": ii.get("height", 0),
                "size": ii.get("size", 0),
            }
    return pages


def character_roster():
    """Every existing '<Name> images' category -> canonical category title."""
    roster, cont = {}, {}
    while True:
        d = api_get(
            {
                "action": "query",
                "list": "allcategories",
                "aclimit": str(_COMMON["wiki_list_limit"]),
                **cont,
            }
        )
        for c in d["query"]["allcategories"]:
            t = c["category"]
            if t.endswith(" images"):
                roster[t[: -len(" images")].lower()] = t
        if "continue" in d:
            cont = d["continue"]
        else:
            return roster


def main():
    in_cat = set(category_files())
    prefixed = set(prefix_files())
    all_titles = sorted(in_cat | prefixed)
    pages = fetch_pages(all_titles)
    inv = {
        "in_category": sorted(in_cat),
        "prefix_only": sorted(prefixed - in_cat),
        "pages": pages,
        "roster": character_roster(),
    }
    json.dump(inv, open(f"{ROOT}/inventory.json", "w"), indent=1, ensure_ascii=False)
    print(
        f'step1: {len(in_cat)} in Category:Stickers, {len(inv["prefix_only"])} strays by prefix, '
        f'{len(pages)} pages fetched, roster {len(inv["roster"])} characters'
    )


if __name__ == "__main__":
    main()
