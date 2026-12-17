# SPDX-License-Identifier: CC0-1.0

"""Step 1: inventory the Stella Odyssey wiki page and its files.

Fetches the current wikitext of "Stella Odyssey" via the API, parses the
episodes table into rows (episode, title, English description, links per
language, preview file), then fetches each preview file's page text,
categories and imageinfo. Read-only.

Usage: python3 step1_inventory.py
Writes data/odyssey_rows.json and data/odyssey_files.json.
"""

import sys, os

from core import wikitext
from core.config import load_flags
from core.storage import save_json
_FLAGS = load_flags("sources/posts")
from core.wiki import api_get

PAGE = _FLAGS["odyssey_page"]
ACCOUNT_LANG = dict(_FLAGS["odyssey_account_languages"])


def fetch_wikitext(title):
    r = api_get(
        {
            "action": "query",
            "prop": "revisions",
            "titles": title,
            "rvprop": "content",
            "rvslots": "main",
            "rvlimit": "1",
        }
    )
    page = r["query"]["pages"][0]
    return page["revisions"][0]["slots"]["main"]["content"]


def split_rows(text):
    """Split a wikitable into rows of raw cell strings."""
    rows, row, cell = [], None, None
    for line in text.split("\n"):
        if line.startswith("|-"):
            if row is not None:
                rows.append(row)
            row, cell = [], None
        elif line.startswith("|}") or line.startswith("{|"):
            if row is not None:
                rows.append(row)
                row, cell = None, None
        elif row is not None and (
            line.startswith("|") and not line.startswith("|+") or line.startswith("!")
        ):
            cell = [line[1:]]
            row.append(cell)
        elif cell is not None:
            cell.append(line)
    return [["\n".join(c).strip() for c in r] for r in rows if r]


def parse_links(cell):
    links = {}
    for url, label in wikitext.external_links(cell):
        label = (label or "").strip()
        if label in ("EN", "JP", "KR", "CN"):
            lang = label
        elif "bilibili.com" in url:
            lang = "CN"
        else:
            lang = next((v for k, v in ACCOUNT_LANG.items() if k in url), None)
        if lang:
            links[lang] = url
    return links


def parse_rows(text):
    rows = []
    for cells in split_rows(text):
        if len(cells) != 5 or cells[0].startswith("Episode Number"):
            continue
        episode, title, desc, links_cell, preview_cell = cells
        file_title = wikitext.first_wikilink_title(preview_cell, "File:")
        rows.append(
            {
                "episode": episode.strip(),
                "title": title.strip(),
                "description": desc.strip(),
                "links": parse_links(links_cell),
                "preview_file": (
                    file_title[len("File:"):].strip() if file_title else None
                ),
            }
        )
    return rows


def fetch_files(names):
    out = {}
    # Batched categories + imageinfo (no rvlimit: invalid with many titles)
    titles = "|".join("File:" + n for n in names)
    r = api_get(
        {
            "action": "query",
            "prop": "categories|imageinfo",
            "titles": titles,
            "cllimit": "500",
            "iiprop": "url|size",
        }
    )
    info = {}
    for page in r["query"]["pages"]:
        name = page["title"][len("File:") :]
        ii = page.get("imageinfo", [{}])[0]
        info[name] = {
            "categories": [
                c["title"][len("Category:") :] for c in page.get("categories", [])
            ],
            "url": ii.get("url"),
            "width": ii.get("width"),
            "height": ii.get("height"),
            "size": ii.get("size"),
        }
    # Page text one file at a time (rvlimit is single-page only)
    for n in names:
        out[n] = dict(info.get(n, {}))
        out[n]["page_text"] = fetch_wikitext("File:" + n)
    return out


def main():
    text = fetch_wikitext(PAGE)
    rows = parse_rows(text)
    print(f"rows parsed: {len(rows)}", flush=True)
    for r in rows:
        print(
            f"  {r['episode']:>12} | {r['title']} | links={sorted(r['links'])} "
            f"| {r['preview_file']}",
            flush=True,
        )
    save_json("odyssey_rows.json", rows)
    files = fetch_files([r["preview_file"] for r in rows])
    save_json("odyssey_files.json", files)
    print(f"files fetched: {len(files)}", flush=True)


if __name__ == "__main__":
    main()
