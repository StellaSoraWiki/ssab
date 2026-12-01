"""Build a dry-run plan for the Stella Odyssey workflow.

The plan adds missing post links and prepares file names and page text. It
writes a JSON plan and does not edit the wiki.
"""

import os, re, sys

from shared.storage import load_json, save_json
from shared.wiki import api_get

SERIES = "Stella Odyssey"
SUMMARIES = {
    "post_upload": "Upload post",
    "post_add_template_and_source": "Add {{Sticker}} template, source",
    "file_move_series": "Add series to file name",
    "page_add_post": "Add post",
    "page_add_links": "Add missing links",
}
LANGS = ("EN", "JP", "KR")


def split_base(fname):
    base, ext = fname.rsplit(".", 1)
    if base.startswith(SERIES + " "):
        base = base[len(SERIES) + 1 :]
    for lang in LANGS:
        if base.endswith(" " + lang):
            base = base[: -(len(lang) + 1)]
            break
    return base, ext


def target_name(title, lang, ext):
    return f"{SERIES} {title} {lang}.{ext}"


def fetch_file_state(title):
    r = api_get(
        {
            "action": "query",
            "prop": "revisions|categories",
            "titles": "File:" + title,
            "rvprop": "content",
            "rvslots": "main",
            "rvlimit": "1",
            "cllimit": "500",
        }
    )
    page = r["query"]["pages"][0]
    if "missing" in page:
        return None, []
    text = page["revisions"][0]["slots"]["main"]["content"]
    cats = [c["title"][len("Category:") :] for c in page.get("categories", [])]
    return text, cats


def check_existence(titles):
    out = {}
    for i in range(0, len(titles), 50):
        chunk = titles[i : i + 50]
        r = api_get(
            {
                "action": "query",
                "prop": "info",
                "titles": "|".join("File:" + t for t in chunk),
            }
        )
        for page in r["query"]["pages"]:
            out[page["title"][len("File:") :]] = "missing" not in page
    return out


def category_lines(page_text, api_categories):
    lines = [
        ln.strip()
        for ln in page_text.split("\n")
        if ln.strip().startswith("[[Category:")
    ]
    if lines:
        return lines
    return [f"[[Category:{c}]]" for c in api_categories]


def main():
    rows = load_json("odyssey_rows.json")
    files = load_json("odyssey_files.json")
    match = load_json("odyssey_match.json")
    mrec = {r["episode"]: r for r in match["rows"]}
    exceptions = list(match["exceptions"])
    # Precise wording for the Announcement description difference.
    for e in exceptions:
        if e["kind"] == "description":
            body = [ln for ln in e["post_body"].split("\n") if ln.strip()]
            wiki = [ln for ln in e["wiki_description"].split("\n") if ln.strip()]
            if body == wiki:
                e["detail"] = (
                    "wiki description matches the EN post body "
                    "except for one blank line where the removed "
                    "credit line stood"
                )

    renames, moves, en_edits, uploads, fills = [], [], [], [], []
    existence_titles = []
    prepared = {}

    for row in rows:
        ep = row["episode"]
        m = mrec[ep]
        current = row["preview_file"]
        text = files[current]["page_text"]
        api_cats = files[current]["categories"]
        effective, redirect_from = current, None
        if text.startswith("#REDIRECT"):
            tgt = re.search(r"\[\[File:([^\]]+)\]\]", text).group(1)
            redirect_from, effective = current, tgt
            text, api_cats = fetch_file_state(tgt)
            exceptions.append(
                {
                    "episode": ep,
                    "kind": "already_redirect",
                    "detail": f'preview name "{current}" is already a redirect to '
                    f'"{tgt}"; no move needed for this row',
                }
            )
        title, ext = split_base(effective)
        target_en = target_name(title, "EN", ext)
        status = (
            "already_redirect"
            if redirect_from
            else "compliant" if target_en == effective else "move"
        )
        renames.append(
            {
                "episode": ep,
                "preview_file": current,
                "effective_file": effective,
                "target": target_en,
                "status": status,
            }
        )
        if status == "move":
            moves.append(
                {
                    "episode": ep,
                    "from": effective,
                    "to": target_en,
                    "summary_key": "file_move_series",
                    "summary": SUMMARIES["file_move_series"],
                    "leaves_redirect": True,
                }
            )
            existence_titles.append(target_en)
        prepared[ep] = {
            "title": title,
            "ext": ext,
            "text": text,
            "api_cats": api_cats,
            "target_en": target_en,
        }

        # EN page text plan.
        en_url = m["en"]["url"]
        retrieved = f"Retrieved from {en_url}"
        kept = [
            ln
            for ln in text.split("\n")
            if ln.strip() and ln.strip() != retrieved and ln.strip() != "{{Sticker}}"
        ]
        planned = "\n".join(["{{Sticker}}", retrieved] + kept)
        notes = []
        if "== Summary ==" in text:
            notes.append(
                "file already has a == Summary == section; its "
                "content lines are preserved after the new lines"
            )
        if any(retrieved in ln and ln.strip() != retrieved for ln in text.split("\n")):
            notes.append(
                "the existing Retrieved line is glued to a category "
                "on one line and is preserved as-is, so the source "
                "URL appears twice in the planned text"
            )
            exceptions.append(
                {
                    "episode": ep,
                    "kind": "plan_note",
                    "detail": "existing page text has the Retrieved from line "
                    "glued to a category line (no newline); preserved "
                    "as-is in the plan, source URL appears twice",
                }
            )
        en_edits.append(
            {
                "episode": ep,
                "file": target_en,
                "applies_after_move": status == "move",
                "current_text": text,
                "planned_text": planned,
                "summary_key": "post_add_template_and_source",
                "summary": SUMMARIES["post_add_template_and_source"],
                "notes": notes,
            }
        )

        # JP/KR upload plans.
        cats = category_lines(text, api_cats)
        for lang in ("JP", "KR"):
            mm = m[lang.lower()]
            if mm.get("post_id") and mm.get("confidence") in ("high", "medium"):
                img_ext = mm["image_url"].split("?")[0].rsplit(".", 1)[-1]
                tgt = target_name(title, lang, img_ext)
                uploads.append(
                    {
                        "episode": ep,
                        "lang": lang,
                        "file": tgt,
                        "source_post": mm["url"],
                        "source_image": mm["image_url"],
                        "confidence": mm["confidence"],
                        "planned_text": "\n".join(
                            ["{{Sticker}}", f"Retrieved from {mm['url']}"] + cats
                        ),
                        "categories": cats,
                        "summary_key": "post_upload",
                        "summary": SUMMARIES["post_upload"],
                    }
                )
                existence_titles.append(tgt)
            else:
                exceptions.append(
                    {
                        "episode": ep,
                        "kind": "plan_skip",
                        "detail": f"no {lang} upload planned "
                        f"(confidence {mm.get('confidence')})",
                    }
                )
        if not cats:
            exceptions.append(
                {
                    "episode": ep,
                    "kind": "data_note",
                    "detail": "EN file page has no categories; JP/KR uploads "
                    "would carry none either",
                }
            )

        # Page link fills.
        add = {}
        for lang in ("JP", "KR"):
            mm = m[lang.lower()]
            if lang not in row["links"] and mm.get("post_id"):
                add[lang] = f"[{mm['url']} {lang}]"
        if add:
            fills.append(
                {
                    "episode": ep,
                    "page": SERIES,
                    "add": add,
                    "summary_key": "page_add_links",
                    "summary": SUMMARIES["page_add_links"],
                }
            )

    exists = check_existence(sorted(set(existence_titles)))
    for mv in moves:
        mv["target_exists"] = exists.get(mv["to"], None)
        if mv["target_exists"]:
            exceptions.append(
                {
                    "episode": mv["episode"],
                    "kind": "plan_conflict",
                    "detail": f"move target {mv['to']} already exists on the wiki",
                }
            )
    for up in uploads:
        up["already_exists"] = exists.get(up["file"], None)
        if up["already_exists"]:
            exceptions.append(
                {
                    "episode": up["episode"],
                    "kind": "upload_exists",
                    "detail": f"planned {up['lang']} upload {up['file']} already "
                    f"exists on the wiki (previously uploaded with a "
                    f"== Summary == Retrieved line citing the same "
                    f"post); it needs a page-text decision, not an upload",
                }
            )

    # Ep 16's table EN link points at ep 15's post; replacing a wrong link
    # is not one of the configured summaries -> flag, do not plan it.
    for e in exceptions:
        if e["kind"] == "en_link":
            exceptions.append(
                {
                    "episode": e["episode"],
                    "kind": "uncovered_edit",
                    "detail": "the Stella Odyssey table EN link for this episode "
                    "points at the wrong post; correcting it is not "
                    "covered by the configured edit summaries",
                }
            )

    plan = {
        "series": SERIES,
        "summaries": SUMMARIES,
        "renames_check": renames,
        "moves": moves,
        "en_page_edits": en_edits,
        "uploads": uploads,
        "page_link_fills": fills,
        "exceptions": exceptions,
        "counts": {
            "rows": len(rows),
            "noncompliant_preview_names": sum(
                1 for r in renames if r["status"] != "compliant"
            ),
            "moves_planned": len(moves),
            "already_redirect": sum(
                1 for r in renames if r["status"] == "already_redirect"
            ),
            "compliant": sum(1 for r in renames if r["status"] == "compliant"),
            "en_page_edits": len(en_edits),
            "uploads_jp": sum(1 for u in uploads if u["lang"] == "JP"),
            "uploads_kr": sum(1 for u in uploads if u["lang"] == "KR"),
            "link_fill_rows": len(fills),
            "link_fills_total": sum(len(f["add"]) for f in fills),
            "exceptions": len(exceptions),
        },
    }
    save_json("odyssey_plan.json", plan)
    print(plan["counts"], flush=True)
    print("moves:", flush=True)
    for mv in moves:
        print(
            f"  {mv['from']} -> {mv['to']} (target exists: {mv['target_exists']})",
            flush=True,
        )


if __name__ == "__main__":
    main()
