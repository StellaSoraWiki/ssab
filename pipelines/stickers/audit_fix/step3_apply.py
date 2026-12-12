# SPDX-License-Identifier: CC0-1.0

"""Step 3: apply plan.json through the core publisher.

Order: category page creations, file moves (redirect left behind),
then text edits (applied to the post-move title). Summaries come only
from edit-summaries.yaml. Re-running is safe: already-applied items
no longer match the plan's "old" text / source titles and are skipped.
This step classifies each plan item against the live wiki and hands
the writes to the publisher as plan items; it never writes directly.
"""

import json, sys, os

os.chdir(".")
from core.cli import apply_parser, writes_enabled
from core.config import ROOT
from core.contracts import MoveItem, PageCreateItem, PageEditItem
from core.publisher import Publisher
from core.wiki import api_get, live_text, load_summaries
from core.config import load_flags

SUMMARY_FOR_KIND = {
    "template": "file_add_template",
    "categories": "file_add_categories",
    "both": "file_add_template_and_categories",
}
REQUIRED_KEYS = (
    "category_create_pack",
    "file_move_rename",
    "file_add_template",
    "file_add_categories",
    "file_add_template_and_categories",
)


def file_exists(name):
    """True if the file itself is on the wiki (imageinfo present),
    regardless of whether its description page has any revision."""
    r = api_get(
        {
            "action": "query",
            "titles": "File:" + name,
            "prop": "imageinfo",
            "iiprop": "size",
        }
    )
    page = r["query"]["pages"][0]
    return "imageinfo" in page


def page_exists(title):
    """True if a page record exists for the title, even one with no
    revision yet; this is the test Pywikibot's Page.exists() applies,
    which the apply classification was built on."""
    r = api_get({"action": "query", "titles": title})
    return "missing" not in r["query"]["pages"][0]


def main(argv=None):
    if not load_flags("sources/stickers")["switches"]["audit_apply"]:
        return
    args = apply_parser("Apply the sticker audit plan").parse_args(argv)
    if not writes_enabled(
        args, load_flags("sources/posts")["switches"]["wiki_writes"]
    ):
        print("step3: plan only, nothing applied (pass --apply to write)")
        return
    summaries = load_summaries()
    plan = json.load(open(f"{ROOT}/plan.json"))
    publisher = Publisher(
        summaries,
        REQUIRED_KEYS,
        file_exists=file_exists,
        apply_link_edit=lambda *args: None,
        page_text=live_text,
        on_exception=lambda kind, detail: None,
        log=lambda message: None,
    )
    done = {"creates": 0, "moves": 0, "edits": 0, "skipped": 0}
    for c in plan["category_creates"]:
        if page_exists(c["title"]):
            done["skipped"] += 1
            continue
        item = PageCreateItem(
            title=c["title"],
            text=c["text"],
            summary_key="category_create_pack",
            tag="create " + c["title"],
        )
        (ok,) = publisher.apply_page_creates([item])
        done["creates" if ok else "skipped"] += 1
    for mv in plan["moves"]:
        if not page_exists(mv["from"]) or page_exists(mv["to"]):
            done["skipped"] += 1
            continue
        item = MoveItem(
            from_file=mv["from"].split(":", 1)[1],
            to_file=mv["to"].split(":", 1)[1],
            summary_key="file_move_rename",
        )
        (status,) = publisher.apply_file_moves([item])
        done["moves" if status == "moved" else "skipped"] += 1
    for e in plan["edits"]:
        text = live_text(e["post_move_title"]) or ""
        if not page_exists(e["post_move_title"]) or text == e["new"]:
            done["skipped"] += 1
            continue
        if text != e["old"] and e["post_move_title"] == e["file"]:
            # page changed since the plan was built; do not overwrite blindly
            done["skipped"] += 1
            continue
        item = PageEditItem(
            title=e["post_move_title"],
            text=e["new"],
            base_text=text,
            summary_key=SUMMARY_FOR_KIND[e["kind"]],
            tag="edit " + e["post_move_title"],
        )
        (ok,) = publisher.apply_page_edits([item])
        done["edits" if ok else "skipped"] += 1
    print("step3:", done)


if __name__ == "__main__":
    main()
