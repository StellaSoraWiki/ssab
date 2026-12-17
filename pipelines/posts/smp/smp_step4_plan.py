# SPDX-License-Identifier: CC0-1.0

"""Build a dry-run plan for Social Media Posts.

Naming and page-text rules follow the Stella Odyssey workflow:
- Names: "<Series> <Title> <LANG>.<ext>"; <Title> is the file's current
  base name minus the series prefix and any language suffix. Moves leave
  redirects (file_move_series). For Misti's, the file-name prefix is
  "Misti Investigation Journal" (the form 28 of 29 existing files use;
  the section header's apostrophe form is the one exception).
- Image file pages: "{{Sticker}}" + two newlines + "Retrieved from
  <that language's post URL>" + categories. Categories mirror the EN
  file's final set, except the language category follows the file
  (English images -> Japanese/Korean images for JP/KR).
- Video file pages: the Retrieved-from line + categories, no template.
- Multi-image posts: the wiki file is the primary (unnumbered); extras
  are numbered by their 1-based post position before the language code,
  in every language including EN.
- Page rows: fill missing language links (page_add_links), fix wrong
  links (page_fix_link). No new rows.
- Summaries come only from edit-summaries.yaml (load_summaries).

Usage: python3 smp_step4_plan.py
Reads data/smp_rows.json, data/smp_files.json, data/smp_match.json.
Writes data/smp_plan.json. No wiki changes.
"""

import os, sys
from collections import Counter

from core import wikitext
from core.wiki import load_summaries
from core.storage import load_json, save_json
from core.wiki import api_get

from core.config import load_flags

_COMMON = load_flags("core/common")

_FLAGS = load_flags("sources/posts")

PREFIX = _FLAGS["filename_prefixes"]
PREFIX_VARIANTS = _FLAGS["prefix_variants"]
LANGS = tuple(_FLAGS["languages"])
LANG_CAT = _FLAGS["language_categories"]
VIDEO_EXTS = tuple(_FLAGS["video_extensions"])


def split_base(fname, series):
    base, ext = fname.rsplit(".", 1)
    prefixes = PREFIX_VARIANTS.get(series, [PREFIX[series]])
    for p in prefixes:
        if base.startswith(p + " "):
            base = base[len(p) + 1 :]
            break
    for lang in LANGS:
        if base.endswith(" " + lang):
            base = base[: -(len(lang) + 1)]
            break
    return base, ext


def target_name(series, title, lang, ext, number=None):
    mid = f"{title} {number}" if number else title
    return f"{PREFIX[series]} {mid} {lang}.{ext}"


def cat_lines(text):
    return wikitext.category_links(text)


def other_lines(text, drop_retrieved_urls=()):
    """Existing content lines worth preserving: everything except the
    {{Sticker}} line, category lines, and Retrieved lines citing one of
    drop_retrieved_urls."""
    out = []
    for ln in (text or "").split("\n"):
        s = ln.strip()
        if not s or s == "{{Sticker}}" or wikitext.is_category_link(s):
            continue
        if s.startswith("Retrieved from ") and any(u in s for u in drop_retrieved_urls):
            continue
        out.append(ln)
    return out


def fetch_file_state(title):
    r = api_get(
        {
            "action": "query",
            "prop": "revisions|categories",
            "titles": "File:" + title,
            "rvprop": "content",
            "rvslots": "main",
            "rvlimit": "1",
            "cllimit": str(_COMMON["wiki_list_limit"]),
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
    for i in range(0, len(titles), _COMMON["wiki_batch_size"]):
        chunk = titles[i : i + _COMMON["wiki_batch_size"]]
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


def build_text(is_video, retrieved_url, cats, preserved):
    lines = []
    if not is_video:
        lines.append("{{Sticker}}")
        lines.append("")
    lines.append(f"Retrieved from {retrieved_url}")
    lines.extend(preserved)
    lines.extend(cats)
    return "\n".join(lines)


def swap_cats(cats, lang):
    out = []
    for c in cats:
        inner = wikitext.category_name(c)
        if inner in LANG_CAT.values():
            out.append(f"[[Category:{LANG_CAT[lang]}]]")
        else:
            out.append(c)
    return out


def main():
    summaries = load_summaries()
    rows = {r["row_id"]: r for r in load_json("smp_rows.json")}
    files = load_json("smp_files.json")
    match = load_json("smp_match.json")
    mrec = {r["row_id"]: r for r in match["rows"]}
    exceptions = list(match["exceptions"])

    # sibling category sets per series (from EN files that have any)
    sibling_sets = {}
    for row in rows.values():
        m = mrec[row["row_id"]]
        series = m.get("series")
        if not series:
            continue
        cats = cat_lines(files[row["preview_file"]].get("page_text"))
        if cats:
            sibling_sets.setdefault(series, Counter())[tuple(cats)] += 1
    sibling_mode = {}
    for series, counter in sibling_sets.items():
        sibling_mode[series] = list(counter.most_common(1)[0][0])
    print("sibling category modes:", sibling_mode, flush=True)

    moves, en_edits, uploads, standardize, fills, fixes = [], [], [], [], [], []
    renames = []
    existence = []

    for row in rows.values():
        rid = row["row_id"]
        m = mrec[rid]
        series = m.get("series")
        if not series or not m.get("en"):
            if series and not m.get("en"):
                exceptions.append(
                    {
                        "row_id": rid,
                        "kind": "plan_skip",
                        "detail": "no EN post; row skipped",
                    }
                )
            continue
        fname = row["preview_file"]
        text = files[fname].get("page_text") or ""
        api_cats = files[fname].get("categories") or []
        effective = fname
        if text.startswith("#REDIRECT"):
            file_title = wikitext.first_wikilink_title(text, "File:")
            if file_title:
                effective = file_title[len("File:"):]
                text, api_cats = fetch_file_state(effective)
                text = text or ""
                exceptions.append(
                    {
                        "row_id": rid,
                        "kind": "already_redirect",
                        "detail": f'preview "{fname}" already redirects to '
                        f'"{effective}"; no move for this row',
                    }
                )
        title, ext = split_base(effective, series)
        is_video = ext.lower() in VIDEO_EXTS
        target_en = target_name(series, title, "EN", ext)
        status = "compliant" if target_en == effective else "move"
        renames.append(
            {
                "row_id": rid,
                "preview_file": fname,
                "effective_file": effective,
                "target": target_en,
                "status": status,
            }
        )
        if status == "move":
            moves.append(
                {
                    "row_id": rid,
                    "from": effective,
                    "to": target_en,
                    "summary_key": _FLAGS["summary_keys"]["file_move_series"],
                }
            )
            existence.append(target_en)

        # ---- EN final text -------------------------------------------
        en = m["en"]
        cur_cats = cat_lines(text) or [f"[[Category:{c}]]" for c in api_cats]
        final_cats = list(cur_cats)
        cats_added = False
        if not final_cats and sibling_mode.get(series):
            final_cats = list(sibling_mode[series])
            cats_added = True
            exceptions.append(
                {
                    "row_id": rid,
                    "kind": "data_note",
                    "detail": f"EN file had no categories; giving it the "
                    f"{series} sibling set {final_cats}",
                }
            )
        if not final_cats:
            exceptions.append(
                {
                    "row_id": rid,
                    "kind": "data_note",
                    "detail": "EN file has no categories and the series has "
                    "no categorized sibling to copy",
                }
            )
        preserved = other_lines(text, drop_retrieved_urls=(en["url"],))
        foreign_retrieved = [
            ln
            for ln in text.split("\n")
            if ln.strip().startswith("Retrieved from ") and en["url"] not in ln
        ]
        if foreign_retrieved:
            exceptions.append(
                {
                    "row_id": rid,
                    "kind": "en_retrieved_mismatch",
                    "detail": f"existing Retrieved line cites a different "
                    f"post: {foreign_retrieved}; EN edit skipped",
                }
            )
            continue
        final_text = build_text(is_video, en["url"], final_cats, preserved)
        if final_text != text:
            template_missing = not is_video and "{{Sticker}}" not in text
            source_missing = f'Retrieved from {en["url"]}' not in text
            cats_changed = final_cats != cur_cats
            if template_missing and cats_changed:
                key = "file_add_template_and_categories"
            elif cats_changed and not template_missing and not source_missing:
                key = "file_add_categories"
            elif template_missing or source_missing:
                key = "post_add_template_and_source"
            elif cats_changed:
                key = "file_add_categories"
            else:
                key = "post_add_template_and_source"
            en_edits.append(
                {
                    "row_id": rid,
                    "file": target_en,
                    "applies_after_move": status == "move",
                    "current_text": text,
                    "planned_text": final_text,
                    "summary_key": key,
                }
            )
        en_final_cats = final_cats

        # ---- JP/KR uploads / standardize / extras ---------------------
        en_images = en.get("images") or []
        en_primary_idx = en.get("image_index")
        multi = not is_video and len(en_images) > 1
        if multi and en_primary_idx not in (0, None):
            exceptions.append(
                {
                    "row_id": rid,
                    "kind": "multi_image",
                    "detail": f"EN post has {len(en_images)} images and the "
                    f"wiki file matches #{en_primary_idx + 1}, not "
                    f"#1; extras skipped (numbering unsettled)",
                }
            )
            multi = False
        for lang in ("JP", "KR"):
            mm = m.get(lang.lower()) or {}
            if not mm.get("post_id") or mm.get("confidence") not in ("high", "medium"):
                continue
            cats = swap_cats(en_final_cats, lang)
            if is_video:
                tgt = target_name(series, title, lang, ext)
                item = {
                    "row_id": rid,
                    "lang": lang,
                    "file": tgt,
                    "is_video": True,
                    "source_post": mm["url"],
                    "source_media": mm.get("video_url"),
                    "planned_text": build_text(True, mm["url"], cats, []),
                    "summary_key": _FLAGS["summary_keys"]["post_upload"],
                }
                (standardize if False else uploads).append(item)
                existence.append(tgt)
                continue
            # primary image
            tgt = target_name(
                series,
                title,
                lang,
                (
                    mm["image_url"].split("?")[0].rsplit(".", 1)[-1]
                    if mm.get("image_url")
                    else ext
                ),
            )
            planned = build_text(False, mm["url"], cats, [])
            if mm.get("existing_file"):
                # pre-existing JP/KR file at an underscore name: move it
                # to the target name and standardize its page instead of
                # uploading a duplicate
                moves.append(
                    {
                        "row_id": rid,
                        "from": mm["existing_file"],
                        "to": tgt,
                        "summary_key": _FLAGS["summary_keys"]["file_move_series"],
                    }
                )
                existence.append(tgt)
                cur_text, _ = fetch_file_state(mm["existing_file"])
                standardize.append(
                    {
                        "row_id": rid,
                        "lang": lang,
                        "file": tgt,
                        "current_text": cur_text,
                        "planned_text": planned,
                        "summary_key": _FLAGS["summary_keys"]["post_add_template_and_source"],
                    }
                )
                exceptions.append(
                    {
                        "row_id": rid,
                        "kind": "upload_exists",
                        "detail": f"pre-existing {lang} file "
                        f"{mm['existing_file']} will be moved to "
                        f"{tgt} and standardized",
                    }
                )
            else:
                uploads.append(
                    {
                        "row_id": rid,
                        "lang": lang,
                        "file": tgt,
                        "is_video": False,
                        "source_post": mm["url"],
                        "source_media": mm.get("image_url"),
                        "planned_text": planned,
                        "summary_key": _FLAGS["summary_keys"]["post_upload"],
                    }
                )
                existence.append(tgt)
            # extras: positions 2..n, same numbering every language
            if multi:
                lang_images = mm.get("images") or []
                for pos in range(2, len(en_images) + 1):
                    if pos - 1 >= len(lang_images):
                        exceptions.append(
                            {
                                "row_id": rid,
                                "kind": "multi_image",
                                "detail": f"{lang} post has no image #{pos} "
                                f"for the extra",
                            }
                        )
                        continue
                    etgt = target_name(
                        series,
                        title,
                        lang,
                        lang_images[pos - 1].split("?")[0].rsplit(".", 1)[-1],
                        number=pos,
                    )
                    uploads.append(
                        {
                            "row_id": rid,
                            "lang": lang,
                            "file": etgt,
                            "is_video": False,
                            "extra_number": pos,
                            "source_post": mm["url"],
                            "source_media": lang_images[pos - 1],
                            "planned_text": build_text(False, mm["url"], cats, []),
                            "summary_key": _FLAGS["summary_keys"]["post_upload"],
                        }
                    )
                    existence.append(etgt)
        # EN extras (positions 2..n)
        if multi:
            for pos in range(2, len(en_images) + 1):
                etgt = target_name(
                    series,
                    title,
                    "EN",
                    en_images[pos - 1].split("?")[0].rsplit(".", 1)[-1],
                    number=pos,
                )
                uploads.append(
                    {
                        "row_id": rid,
                        "lang": "EN",
                        "file": etgt,
                        "is_video": False,
                        "extra_number": pos,
                        "source_post": en["url"],
                        "source_media": en_images[pos - 1],
                        "planned_text": build_text(False, en["url"], en_final_cats, []),
                        "summary_key": _FLAGS["summary_keys"]["post_upload"],
                    }
                )
                existence.append(etgt)

        # ---- page link fills / fixes ----------------------------------
        add, fix = {}, {}
        for lang in LANGS:
            mm = en if lang == "EN" else (m.get(lang.lower()) or {})
            if not mm.get("post_id"):
                continue
            cur = row["links"].get(lang)
            if cur is None:
                add[lang] = f"[{mm['url']} {lang}]"
            elif mm["post_id"] not in cur:
                fix[lang] = {"from_url": cur, "to_url": mm["url"]}
        if add:
            fills.append(
                {
                    "row_id": rid,
                    "page": "Social Media Posts",
                    "add": add,
                    "summary_key": _FLAGS["summary_keys"]["page_add_links"],
                }
            )
        if fix:
            fixes.append(
                {
                    "row_id": rid,
                    "page": "Social Media Posts",
                    "fix": fix,
                    "summary_key": _FLAGS["summary_keys"]["page_fix_link"],
                }
            )

    exists = check_existence(sorted(set(existence)))
    for mv in moves:
        mv["target_exists"] = exists.get(mv["to"], None)
        if mv["target_exists"]:
            exceptions.append(
                {
                    "row_id": mv["row_id"],
                    "kind": "plan_conflict",
                    "detail": f"move target {mv['to']} already " f"exists",
                }
            )
    # Evidence moves whose target already exists as a space-style file
    # (verified against the post at distance ~0): drop the move and
    # standardize the space-style file with its OWN current text; the
    # underscore duplicate is left untouched
    ev_from = {}
    for r in match["rows"]:
        for lang in ("jp", "kr"):
            ef = (r.get(lang) or {}).get("existing_file")
            if ef:
                ev_from[ef] = r["row_id"]
    kept_moves = []
    for mv in moves:
        if mv["target_exists"] and mv["from"] in ev_from:
            for st in standardize:
                if st["file"] == mv["to"] and st["row_id"] == mv["row_id"]:
                    cur_text, _ = fetch_file_state(mv["to"])
                    st["current_text"] = cur_text
            exceptions.append(
                {
                    "row_id": mv["row_id"],
                    "kind": "data_note",
                    "detail": f"target {mv['to']} already exists as a "
                    f"space-style file (image verified against "
                    f"the post); standardizing it instead of "
                    f"moving the underscore duplicate {mv['from']}, "
                    f"which is left untouched",
                }
            )
            continue
        kept_moves.append(mv)
    moves = kept_moves
    kept_uploads = []
    for up in uploads:
        if exists.get(up["file"]):
            if up["is_video"]:
                exceptions.append(
                    {
                        "row_id": up["row_id"],
                        "kind": "upload_exists",
                        "detail": f"planned {up['lang']} video {up['file']} "
                        f"already exists; left untouched (no binned "
                        f"summary covers editing an existing video "
                        f"page)",
                    }
                )
                continue
            cur_text, _ = fetch_file_state(up["file"])
            if cur_text == up["planned_text"]:
                continue  # already in target state
            standardize.append(
                {
                    "row_id": up["row_id"],
                    "lang": up["lang"],
                    "file": up["file"],
                    "current_text": cur_text,
                    "planned_text": up["planned_text"],
                    "summary_key": _FLAGS["summary_keys"]["post_add_template_and_source"],
                }
            )
            exceptions.append(
                {
                    "row_id": up["row_id"],
                    "kind": "upload_exists",
                    "detail": f"planned {up['lang']} upload {up['file']} "
                    f"already exists; planned as a standardize edit "
                    f"instead",
                }
            )
            continue
        kept_uploads.append(up)
    uploads = kept_uploads

    plan = {
        "page": "Social Media Posts",
        "summaries_used": sorted(
            {
                e["summary_key"]
                for e in moves + en_edits + uploads + standardize + fills + fixes
            }
        ),
        "renames_check": renames,
        "moves": moves,
        "en_page_edits": en_edits,
        "uploads": uploads,
        "standardize": standardize,
        "page_link_fills": fills,
        "page_link_fixes": fixes,
        "exceptions": exceptions,
        "counts": {
            "rows": len(rows),
            "moves": len(moves),
            "en_page_edits": len(en_edits),
            "uploads_images": sum(1 for u in uploads if not u["is_video"]),
            "uploads_videos": sum(1 for u in uploads if u["is_video"]),
            "standardize": len(standardize),
            "link_fill_rows": len(fills),
            "link_fills_total": sum(len(f["add"]) for f in fills),
            "link_fix_rows": len(fixes),
            "exceptions": len(exceptions),
        },
    }
    save_json("smp_plan.json", plan)
    print(plan["counts"], flush=True)
    by_series = Counter()
    mrec_series = {r["row_id"]: r.get("series") for r in match["rows"]}
    for e in moves + en_edits + uploads:
        by_series[mrec_series.get(e["row_id"])] += 1
    print("actions by series:", dict(by_series), flush=True)


if __name__ == "__main__":
    main()
