# SPDX-License-Identifier: CC0-1.0

"""Apply the Social Media Posts plan to the wiki.

Reads data/smp_plan.json and data/smp_match.json and applies, per series
in SERIES_ORDER:

  1. file moves (redirect left; paced to stay under the 8/min move cap)
  2. EN file page edits (summary key from the plan)
  3. standardize edits for pre-existing JP/KR files
  4. JP/KR (+EN extra) uploads, images and videos
  5. Social Media Posts page link fixes (page_fix_link), then link
     fills (page_add_links) -- each row exact-matched before saving
  6. purge of all touched pages (batched, <=50 per call)

Summaries come only from edit-summaries.yaml (load_summaries); a missing
key stops the run. Idempotent: anything already in its target state is
skipped; anything in an unexpected state is skipped and reported, never
overwritten. Every action is logged to ../smp-apply.log. All wiki
writes go through the core publisher: this step classifies each item
against the live wiki and hands the writes to the publisher as plan
items.

Usage: python3 smp_step5_apply.py [--apply] [--series NAME ...]

Without --apply the step plans only and writes nothing to the wiki.
"""

import os, sys, time

os.chdir(".")
from core import wikitext
from core.cli import apply_parser, writes_enabled
from core.contracts import FileUploadItem, MoveItem, PageEditItem
from core.media import curl_cached
from core.publisher import Publisher
from core.storage import load_json
from core.wiki import api_get, load_summaries, live_text
from core.config import load_flags

WORK = "."
LOG_PATH = os.path.join(WORK, "smp-apply.log")

_FLAGS = load_flags("sources/posts")
# Plan by default; main() clears this only for --apply with the
# wiki_writes kill switch on
DRY = True
SERIES_ORDER = _FLAGS["smp_series_order"]
ONLY = None

REQUIRED_KEYS = (
    "file_move_series",
    "post_upload",
    "post_add_template_and_source",
    "file_add_template_and_categories",
    "file_add_categories",
    "page_add_links",
    "page_fix_link",
)
MOVE_PAUSE = _FLAGS["smp_move_pause_seconds"]

_log_fh = open(LOG_PATH, "a", encoding="utf-8")


def log(msg):
    line = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()) + " " + msg
    print(line, flush=True)
    _log_fh.write(line + "\n")
    _log_fh.flush()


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


def is_link_line(line):
    return line == "|" or line.startswith("|[") or line.startswith("[")


def find_row_block(lines, preview):
    """Locate (block_start, preview_idx): the links-cell lines directly
    above the preview line. Returns (None, None) unless exactly one
    preview line exists and a well-formed block tops out at a '|' line."""
    hits = [i for i, ln in enumerate(lines) if ("[[File:" + preview) in ln]
    if len(hits) != 1:
        return None, None
    i = hits[0]
    j = i - 1
    # some rows have one blank line between the links block and the
    # preview line; step over it (it stays part of the block)
    if j >= 0 and lines[j] == "" and j - 1 >= 0 and is_link_line(lines[j - 1]):
        j -= 1
    while j >= 0 and is_link_line(lines[j]):
        j -= 1
    block = lines[j + 1 : i]
    if not block or not block[0].startswith("|") or len(block) > 7:
        return None, None
    return j + 1, i


def block_links(block):
    links = {}
    text = "\n".join(block)
    for url, label in wikitext.external_links(text):
        label = (label or "").strip()
        if label in ("EN", "JP", "KR", "CN"):
            links[label] = url
        elif "bilibili.com" in url:
            links["CN"] = url
    return links


def rebuild_block(block, links):
    """Rebuild a links block in its existing style with the given
    lang->url map. Multi-line style: '|' then one link per line.
    Single-line style: '|' + space-separated links. Canonical order
    EN, JP, KR, CN. Returns None if the block has unexpected content."""
    order = ["EN", "JP", "KR", "CN"]
    items = [f"[{links[l]} {l}]" for l in order if l in links]
    trailing_blank = bool(block) and block[-1] == ""
    core = block[:-1] if trailing_blank else block
    if len(core) == 1 or core[0].startswith("|["):
        out = ["|" + " ".join(items)]
    else:
        # multi-line: every non-first line must be exactly one link line
        for ln in core[1:]:
            if not (ln.startswith("[") and ln.endswith("]")):
                return None
        if core[0] not in ("|",):
            return None
        out = ["|"] + items
    return out + ([""] if trailing_blank else [])


def main(argv=None):
    global DRY, ONLY
    parser = apply_parser("Apply the Social Media Posts plan")
    parser.add_argument(
        "--series", nargs="+", metavar="NAME",
        help="apply only these series",
    )
    args = parser.parse_args(argv)
    DRY = not writes_enabled(args, _FLAGS["switches"]["wiki_writes"])
    ONLY = args.series
    summaries = load_summaries()
    missing = [k for k in REQUIRED_KEYS if k not in summaries]
    if missing:
        log("STOP: missing edit summaries: " + ", ".join(missing))
        return 1
    plan = load_json("smp_plan.json")
    match = load_json("smp_match.json")
    series_of = {r["row_id"]: r.get("series") for r in match["rows"]}
    rows_by_id = {r["row_id"]: r for r in load_json("smp_rows.json")}
    log("=== smp step5 apply start (dry-run=%s) ===" % DRY)

    results = {
        "moves": [],
        "en_edits": [],
        "standardized": [],
        "uploads": [],
        "fills": [],
        "fixes": [],
        "problems": [],
    }

    def problem(where, what):
        results["problems"].append((where, what))
        log("PROBLEM %s: %s" % (where, what))

    publisher = Publisher(
        summaries,
        REQUIRED_KEYS,
        file_exists=file_exists,
        apply_link_edit=lambda *args: None,
        page_text=live_text,
        download=curl_cached,
        dry_run=DRY,
        on_exception=problem,
        log=lambda message: None,
    )

    def by_series(items):
        out = {s: [] for s in SERIES_ORDER}
        for it in items:
            s = series_of.get(it["row_id"])
            if s in out:
                out[s].append(it)
        return out

    moves_s = by_series(plan["moves"])
    enedits_s = by_series(plan["en_page_edits"])
    std_s = by_series(plan["standardize"])
    uploads_s = by_series(plan["uploads"])
    fills_s = by_series(plan["page_link_fills"])
    fixes_s = by_series(plan["page_link_fixes"])

    for series in SERIES_ORDER:
        if ONLY and series not in ONLY:
            continue
        log(f"--- series: {series} ---")

        # ---- 1. moves (paced) --------------------------------------
        move_items = [
            MoveItem(from_file=mv["from"], to_file=mv["to"])
            for mv in moves_s[series]
        ]
        move_statuses = publisher.apply_file_moves(
            move_items, pace_seconds=MOVE_PAUSE
        )
        for mv, status in zip(moves_s[series], move_statuses):
            tag = "move %s -> %s" % (mv["from"], mv["to"])
            if status == "already":
                log("SKIP already-moved " + tag)
                results["moves"].append((tag, "already"))
            elif status == "would-move":
                log("DRY would " + tag)
                results["moves"].append((tag, "would-move"))
            elif status == "moved":
                log("DONE " + tag)
                results["moves"].append((tag, "moved"))
            # A "problem" status was already reported by the publisher

        # ---- 2. EN file edits ---------------------------------------
        move_src = {mv["to"]: mv["from"] for mv in plan["moves"]}
        for e in enedits_s[series]:
            title = "File:" + e["file"]
            tag = "en-edit %s" % e["file"]
            live = live_text(title)
            if live is None and DRY and e["file"] in move_src:
                live = live_text("File:" + move_src[e["file"]])
            if live == e["planned_text"]:
                log("SKIP already-done " + tag)
                results["en_edits"].append((tag, "already"))
                continue
            if live != e["current_text"]:
                problem(
                    tag,
                    "live text matches neither expected current "
                    "nor planned; not overwriting. live=%r" % (live,),
                )
                continue
            if DRY:
                log("DRY would edit " + tag)
                results["en_edits"].append((tag, "would-edit"))
                continue
            item = PageEditItem(
                title=title,
                text=e["planned_text"],
                base_text=live,
                summary_key=e["summary_key"],
                tag=tag,
            )
            (ok,) = publisher.apply_page_edits([item])
            if ok:
                log("DONE " + tag)
                results["en_edits"].append((tag, "edited"))

        # ---- 3. standardize ------------------------------------------
        for e in std_s[series]:
            title = "File:" + e["file"]
            tag = "standardize %s" % e["file"]
            live = live_text(title)
            if live is None and DRY and e["file"] in move_src:
                live = live_text("File:" + move_src[e["file"]])
            if live == e["planned_text"]:
                log("SKIP already-done " + tag)
                results["standardized"].append((tag, "already"))
                continue
            if live != e["current_text"]:
                problem(
                    tag,
                    "live text matches neither expected current "
                    "nor planned; not overwriting. live=%r" % (live,),
                )
                continue
            if DRY:
                log("DRY would edit " + tag)
                results["standardized"].append((tag, "would-edit"))
                continue
            item = PageEditItem(
                title=title,
                text=e["planned_text"],
                base_text=live,
                summary_key=e["summary_key"],
                tag=tag,
            )
            (ok,) = publisher.apply_page_edits([item])
            if ok:
                log("DONE " + tag)
                results["standardized"].append((tag, "edited"))

        # ---- 4. uploads ----------------------------------------------
        for u in uploads_s[series]:
            name = u["file"]
            tag = "upload %s" % name
            live = live_text("File:" + name)
            if live == u["planned_text"]:
                log("SKIP already-done " + tag)
                results["uploads"].append((tag, "already"))
                continue
            if live is not None:
                problem(
                    tag,
                    "file exists with unexpected text; not "
                    "touching. live=%r" % (live,),
                )
                continue
            if DRY:
                log("DRY would " + tag + " <- " + str(u["source_media"]))
                results["uploads"].append((tag, "would-upload"))
                continue
            if not u["source_media"]:
                problem(tag, "no source media URL in plan")
                continue
            item = FileUploadItem(
                file=name,
                source_url=u["source_media"],
                text=u["planned_text"],
            )
            status = publisher.apply_file_uploads([item])[name]
            if status == "uploaded":
                log("DONE " + tag)
                results["uploads"].append((tag, "uploaded"))
            elif status == "already":
                log("SKIP already-done " + tag)
                results["uploads"].append((tag, "already"))
            elif status == "standardized":
                log("DONE " + tag)
                results["uploads"].append((tag, "uploaded"))
            # A "problem" status was already reported by the publisher

        # ---- 5. page fixes then fills ---------------------------------
        def apply_page_edit(row_id, kind, mutate, summary_key):
            row = rows_by_id[row_id]
            preview = row["preview_file"]
            tag = f"{kind} {row_id}"
            text = live_text("Social Media Posts")
            lines = text.split("\n")
            start, pi = find_row_block(lines, preview)
            if start is None:
                problem(tag, "row block not found or malformed")
                return
            block = lines[start:pi]
            new_block, changed = mutate(block)
            if new_block is None:
                problem(tag, "block has unexpected content; not editing")
                return
            if not changed:
                log("SKIP already-done " + tag)
                results["fixes" if kind == "link-fix" else "fills"].append(
                    (tag, "already")
                )
                return
            old_chunk = "\n".join(block + [lines[pi]])
            new_chunk = "\n".join(new_block + [lines[pi]])
            if text.count(old_chunk) != 1:
                problem(tag, "row chunk not unique in page text")
                return
            if DRY:
                log("DRY would " + tag)
                results["fixes" if kind == "link-fix" else "fills"].append(
                    (tag, "would-edit")
                )
                return
            item = PageEditItem(
                title=_FLAGS["smp_page"],
                text=text.replace(old_chunk, new_chunk),
                base_text=text,
                summary_key=summary_key,
                tag=tag,
            )
            (ok,) = publisher.apply_page_edits([item])
            if ok:
                log("DONE " + tag)
                results["fixes" if kind == "link-fix" else "fills"].append(
                    (tag, "edited")
                )

        for f in fixes_s[series]:

            def make_fix(fx):
                def mutate(block):
                    links = block_links(block)
                    new = dict(links)
                    changed = False
                    for lang, ch in fx["fix"].items():
                        if links.get(lang) == ch["from_url"]:
                            new[lang] = ch["to_url"]
                            changed = True
                        elif links.get(lang) == ch["to_url"]:
                            pass
                        else:
                            return None, False
                    if not changed:
                        return block, False
                    nb = rebuild_block(block, new)
                    return (nb, True) if nb is not None else (None, False)

                return mutate

            apply_page_edit(f["row_id"], "link-fix", make_fix(f), "page_fix_link")

        for f in fills_s[series]:

            def make_fill(fl):
                def mutate(block):
                    links = block_links(block)
                    new = dict(links)
                    changed = False
                    for lang, linktxt in fl["add"].items():
                        url = linktxt[1 : linktxt.rindex("]")].rsplit(" ", 1)[0]
                        if lang not in links:
                            new[lang] = url
                            changed = True
                    if not changed:
                        return block, False
                    nb = rebuild_block(block, new)
                    return (nb, True) if nb is not None else (None, False)

                return mutate

            apply_page_edit(f["row_id"], "link-fill", make_fill(f), "page_add_links")

    # ---- 6. purge ---------------------------------------------------
    if not DRY and publisher.touched:
        count = len(dict.fromkeys(publisher.touched))
        publisher.purge()
        log(f"purged {count} titles (batched)")

    log("--- apply summary ---")
    for k in ("moves", "en_edits", "standardized", "uploads", "fills", "fixes"):
        from collections import Counter

        log(f"{k}: {dict(Counter(v for _, v in results[k]))}")
    log("problems: %d" % len(results["problems"]))
    for where, what in results["problems"]:
        log("  PROBLEM %s: %s" % (where, what))
    log("=== smp step5 apply end ===")
    return 0 if not results["problems"] else 2


if __name__ == "__main__":
    sys.exit(main())
