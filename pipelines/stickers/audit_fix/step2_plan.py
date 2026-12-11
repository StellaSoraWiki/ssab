# SPDX-License-Identifier: CC0-1.0

"""Step 2: build the deterministic fix plan from inventory.json.

Rules:
- Two valid name formats: with character+ID, or ID only.
- Meowber / Daily Safety Edition files are renamed to include "Pack".
- Character categories use the wiki's established spelling (roster),
  e.g. "Female tyrant images" with a small t.
- Combined characters split into individual categories.
- Drop the Doodles prefix when matching a character name.
- Template: EN files plain {{Sticker}}; a non-EN file whose EN
  counterpart exists gets {{Sticker|parent=File:<EN file>}}; a non-EN
  file with no EN counterpart gets plain {{Sticker}}.
- The "File uploaded with MsUpload" line is dropped.
- Pack category pages are created when missing (checked live in step 3
  plan output here from the roster of existing category pages).
Writes plan.json: {edits, moves, category_creates, report_only}.
"""

import json, sys, os
from core import wikitext
from core.config import ROOT
from pipelines.stickers.sticker_names import parse_name, rename_target, LANG
from core.wiki import api_get
from core.config import load_flags

_COMMON = load_flags("core/common")
_FLAGS = load_flags("sources/stickers")


def split_characters(char, roster):
    """Greedy longest-match split of a character string using the roster."""
    if char is None:
        return []
    if char.startswith("Doodles "):
        char = char[len("Doodles ") :]
    low = char.lower()
    if low in roster:
        return [roster[low]]
    names = sorted(roster.keys(), key=len, reverse=True)
    out, rest = [], low
    while rest:
        hit = next((n for n in names if rest == n or rest.startswith(n + " ")), None)
        if not hit:
            break
        out.append(roster[hit])
        rest = rest[len(hit) :].strip()
    if not rest and out:
        return out
    if not out and " " not in low:
        # A single-word character with no category yet: use the name as written
        return [f"{char} images"]
    return None  # cannot split deterministically


def main():
    inv = json.load(open(f"{ROOT}/inventory.json"))
    pages, roster = inv["pages"], inv["roster"]
    titles = set(pages)
    edits, moves, report_only = [], [], []
    final_state = {}  # title -> (parsed, categories after fix)
    for title in sorted(pages):
        name = title.split(":", 1)[1]
        target = rename_target(name)
        parsed = parse_name(target or name)
        if parsed is None:
            report_only.append(
                {
                    "file": title,
                    "why": "name matches neither format and is not a known rename case",
                }
            )
            continue
        if target:
            moves.append({"from": title, "to": "File:" + target})
        final_state[title] = parsed
    for title in sorted(pages):
        if title not in final_state:
            continue
        parsed = final_state[title]
        info = pages[title]
        text, cats = info["text"], info["categories"]
        chars = split_characters(parsed["character"], roster)
        if chars is None:
            report_only.append(
                {
                    "file": title,
                    "why": f"cannot split character string: {parsed['character']}",
                }
            )
            continue
        wants = [
            _FLAGS["category"],
            LANG[parsed["region"]],
            _FLAGS["pack_category"].format(pack=parsed["pack"]),
        ] + chars
        has_template = wikitext.has_template(text, "Sticker")
        missing = [w for w in wants if w not in cats]
        if not has_template or missing:
            # template line
            if has_template:
                tline = text.split("\n")[0]
            elif parsed["region"] == "EN":
                tline = "{{Sticker}}"
            else:
                # Format rule: parent only when there is NO EN version;
                # then the parent is the highest-resolution existing version
                def version_name(region, ext):
                    return (
                        f'Sticker {region} Pack {parsed["pack"]} '
                        + (f'{parsed["character"]} ' if parsed["character"] else "")
                        + f'{parsed["id"]}.{ext}'
                    )

                has_en = any(
                    "File:" + version_name("EN", e) in titles for e in ("gif", "png")
                )
                if has_en:
                    tline = "{{Sticker}}"
                else:
                    best, best_key = None, None
                    for region in _FLAGS["counterpart_languages"]:
                        for ext in ("gif", "png"):
                            cand = "File:" + version_name(region, ext)
                            if cand in titles:
                                info = pages[cand]
                                key = (
                                    info.get("width", 0) * info.get("height", 0),
                                    info.get("size", 0),
                                )
                                if best_key is None or key > best_key:
                                    best, best_key = cand, key
                    tline = f"{{{{Sticker|parent={best}}}}}" if best else "{{Sticker}}"
            # keep any existing non-category, non-MsUpload lines after the template
            kept = [
                ln
                for ln in text.split("\n")[1 if has_template else 0 :]
                if ln.strip()
                and not wikitext.is_category_link(ln)
                and not ln.startswith("File uploaded with MsUpload")
            ]
            lines = [tline] + kept + [f"[[Category:{w}]]" for w in wants]
            for c in cats:
                if c not in wants:
                    lines.append(f"[[Category:{c}]]")
            kind = (
                "both"
                if (not has_template and missing)
                else "template" if not has_template else "categories"
            )
            edits.append(
                {
                    "file": title,
                    "kind": kind,
                    "old": text,
                    "new": "\n".join(lines),
                    "post_move_title": "File:"
                    + (rename_target(title.split(":", 1)[1]) or title.split(":", 1)[1]),
                }
            )
    # pack category pages to create: wanted pack cats with no page
    existing_cats = set()
    want_packs = sorted(
        {
            _FLAGS["pack_category"].format(pack=parsed["pack"])
            for parsed in final_state.values()
        }
    )
    for i in range(0, len(want_packs), _COMMON["wiki_batch_size"]):
        d = api_get(
            {
                "action": "query",
                "titles": "|".join(
                    "Category:" + c
                    for c in want_packs[i : i + _COMMON["wiki_batch_size"]]
                ),
            }
        )
        for pg in d["query"]["pages"]:
            if "missing" not in pg:
                existing_cats.add(pg["title"].split(":", 1)[1])
    category = _FLAGS["category"]
    creates = [
        {
            "title": "Category:" + c,
            "text": f"{{{{Catnav|{category}}}}}\n[[Category:{category}]]",
        }
        for c in want_packs
        if c not in existing_cats
    ]
    plan = {
        "edits": edits,
        "moves": moves,
        "category_creates": creates,
        "report_only": report_only,
    }
    json.dump(plan, open(f"{ROOT}/plan.json", "w"), indent=1, ensure_ascii=False)
    print(
        f"step2: {len(edits)} file edits, {len(moves)} renames, {len(creates)} category pages to create, "
        f"{len(report_only)} report-only"
    )


if __name__ == "__main__":
    main()
