"""SMP step 1: inventory the Social Media Posts wiki page and its files.

Fetches the current wikitext of "Social Media Posts" via the API, splits
it by == section ==, parses each section's wikitable into rows (title,
English description, links per language, preview file), assigns the
section-level series (Client Observation Report / Misti's Investigation
Journal; the Official Manga rows get series=None here -- their sub-series
is determined in step 3 from the EN post text), then fetches each preview
file's page text, categories and imageinfo. Read-only.

Usage: python3 smp_step1_inventory.py
Writes data/smp_rows.json and data/smp_files.json.
"""

import re, sys, os

from shared.storage import save_json
from shared.wiki import api_get

from shared.config import load_flags

_COMMON = load_flags("common")

_FLAGS = load_flags("posts")

PAGE = _FLAGS["smp_page"]
from shared.pacchi import ACCOUNTS

ACCOUNT_LANG = {account: lang for lang, account in ACCOUNTS.items() if account}
SECTION_SERIES = _FLAGS["section_series"]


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


def split_sections(text):
    """Split page text into [(section_name, section_text)]."""
    parts = re.split(r"^==\s*(.+?)\s*==\s*$", text, flags=re.M)
    # parts: [prelude, name1, body1, name2, body2, ...]
    out = []
    for i in range(1, len(parts), 2):
        out.append((parts[i], parts[i + 1]))
    return out


def split_rows(text):
    """Split a wikitable into rows of raw cell strings.

    Handles multi-line cells and the '||' two-cells-on-one-line form.
    Header rows (cells starting with '!') are returned like data rows;
    the caller filters them.
    """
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
        elif row is not None and line.startswith("||"):
            # empty cell + another cell on the same line
            cell = [""]
            row.append(cell)
            cell = [line[2:]]
            row.append(cell)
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
    for url, label in re.findall(r"\[(https?://[^\s\]]+)(?:\s+([^\]]+))?\]", cell):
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


def parse_section_rows(section, text):
    rows = []
    for cells in split_rows(text):
        if len(cells) < 4:
            continue
        title = cells[0].strip()
        if title in ("Title", "Trekker"):
            continue  # header row
        # The preview cell is the one holding the [[File: link; some rows
        # carry an extra empty cell before it (a bare "|" line followed by
        # a "||[[File:..." line), so locate cells by content, not position.
        pidx = next((i for i, c in enumerate(cells) if "[[File:" in c), None)
        if pidx is None or pidx < 2:
            continue
        preview_cell = cells[pidx]
        links_cell = cells[pidx - 1]
        desc = "\n".join(cells[1 : pidx - 1]).strip()
        m = re.search(r"\[\[File:([^|\]]+)", preview_cell)
        rows.append(
            {
                "section": section,
                "series": SECTION_SERIES.get(section),
                "title": title,
                "description": desc,
                "links": parse_links(links_cell),
                "preview_file": m.group(1).strip() if m else None,
            }
        )
    return rows


def fetch_files(names):
    out = {}
    info = {}
    for i in range(0, len(names), _COMMON["wiki_batch_size"]):
        chunk = names[i : i + _COMMON["wiki_batch_size"]]
        titles = "|".join("File:" + n for n in chunk)
        r = api_get(
            {
                "action": "query",
                "prop": "categories|imageinfo",
                "titles": titles,
                "cllimit": str(_COMMON["wiki_list_limit"]),
                "iiprop": "url|size|mime",
            }
        )
        for page in r["query"]["pages"]:
            name = page["title"][len("File:") :].replace("_", " ")
            ii = page.get("imageinfo", [{}])[0]
            info[name] = {
                "exists": "missing" not in page,
                "categories": [
                    c["title"][len("Category:") :] for c in page.get("categories", [])
                ],
                "url": ii.get("url"),
                "width": ii.get("width"),
                "height": ii.get("height"),
                "size": ii.get("size"),
                "mime": ii.get("mime"),
            }
    for n in names:
        out[n] = dict(info.get(n.replace("_", " "), {"exists": False}))
        try:
            out[n]["page_text"] = fetch_wikitext("File:" + n)
        except Exception:
            out[n]["page_text"] = None
    return out


def main():
    text = fetch_wikitext(PAGE)
    with open("/tmp/smp_wikitext_fresh.txt", "w", encoding="utf-8") as fh:
        fh.write(text)
    rows = []
    for section, body in split_sections(text):
        srows = parse_section_rows(section, body)
        print(f"section {section!r}: {len(srows)} rows", flush=True)
        rows.extend(srows)
    for i, r in enumerate(rows):
        r["row_id"] = f"{r['section']}#{i}"
    print(f"total rows: {len(rows)}", flush=True)
    save_json("smp_rows.json", rows)
    names = [r["preview_file"] for r in rows if r["preview_file"]]
    files = fetch_files(names)
    missing = [n for n, f in files.items() if not f.get("exists")]
    print(f"files fetched: {len(files)}, missing on wiki: {missing}", flush=True)
    save_json("smp_files.json", files)


if __name__ == "__main__":
    main()
