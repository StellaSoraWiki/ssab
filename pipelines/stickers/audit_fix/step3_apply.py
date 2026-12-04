"""Step 3: apply plan.json with Pywikibot (bot account, fixed user agent).

Order: category page creations, file moves (redirect left behind),
then text edits (applied to the post-move title). Summaries come only
from edit-summaries.yaml. Re-running is safe: already-applied items
no longer match the plan's "old" text / source titles and are skipped.
"""

import json, sys, os

os.chdir(".")
from shared.config import ROOT
from shared.wiki import load_summaries
from shared.wiki import login_wiki, wiki_client
from shared.config import load_flags

SUMMARY_FOR_KIND = {
    "template": "file_add_template",
    "categories": "file_add_categories",
    "both": "file_add_template_and_categories",
}


def main():
    if not load_flags("sources/stickers")["switches"]["audit_apply"]:
        return
    if "--dry-run" in sys.argv or not load_flags("sources/posts")["switches"]["wiki_writes"]:
        print("step3: dry run, nothing applied")
        return
    summaries = load_summaries()
    plan = json.load(open(f"{ROOT}/plan.json"))
    site = wiki_client().Site()
    login_wiki(site)
    done = {"creates": 0, "moves": 0, "edits": 0, "skipped": 0}
    for c in plan["category_creates"]:
        page = wiki_client().Page(site, c["title"])
        if page.exists():
            done["skipped"] += 1
            continue
        page.text = c["text"]
        page.save(summary=summaries["category_create_pack"])
        done["creates"] += 1
    for mv in plan["moves"]:
        src = wiki_client().FilePage(site, mv["from"])
        dst = wiki_client().FilePage(site, mv["to"])
        if not src.exists() or dst.exists():
            done["skipped"] += 1
            continue
        src.move(mv["to"], reason=summaries["file_move_rename"], noredirect=False)
        done["moves"] += 1
    for e in plan["edits"]:
        page = wiki_client().FilePage(site, e["post_move_title"])
        if not page.exists() or (page.text or "") == e["new"]:
            done["skipped"] += 1
            continue
        if (page.text or "") != e["old"] and e["post_move_title"] == e["file"]:
            # page changed since the plan was built; do not overwrite blindly
            done["skipped"] += 1
            continue
        page.text = e["new"]
        page.save(summary=summaries[SUMMARY_FOR_KIND[e["kind"]]])
        done["edits"] += 1
    print("step3:", done)


if __name__ == "__main__":
    main()
