"""Apply the Social Media Posts plan to the wiki.

Reads data/smp_plan.json and data/smp_match.json and applies, per series
in SERIES_ORDER:

  1. file moves (redirect left; paced to stay under the 8/min move cap)
  2. EN file page edits (summary key from the plan)
  3. standardize edits for pre-existing JP/KR files
  4. JP/KR (+EN extra) uploads, images and videos
  5. Social Media Posts page link fixes (page_fix_link), then link
     fills (page_add_links) -- each row exact-matched before saving
  6. purge of the series' touched pages (batched, <=50 per call)

Summaries come only from edit-summaries.yaml (load_summaries); a missing
key stops the run. Idempotent: anything already in its target state is
skipped; anything in an unexpected state is skipped and reported, never
overwritten. Every action is logged to ../smp-apply.log.

Usage: python3 smp_step5_apply.py [--dry-run] [--series NAME ...]
"""

import os, sys, time

os.chdir(".")
from shared.wiki import load_summaries, live_text
from shared.media import curl_cached
from shared.storage import load_json
from shared.wiki import login_wiki, wiki_client
from shared.config import load_flags

WORK = "."
LOG_PATH = os.path.join(WORK, "smp-apply.log")

_COMMON = load_flags("common")

_FLAGS = load_flags("posts")
DRY = "--dry-run" in sys.argv or not _FLAGS["switches"]["wiki_writes"]
SERIES_ORDER = _FLAGS["smp_series_order"]
ONLY = None
if "--series" in sys.argv:
    i = sys.argv.index("--series")
    ONLY = sys.argv[i + 1 :]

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
    import re

    links = {}
    text = "\n".join(block)
    for url, label in re.findall(r"\[(https?://[^\s\]]+)(?:\s+([^\]]+))?\]", text):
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


def main():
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

    site = wiki_client().Site()
    if not DRY:
        login_wiki(site)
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
        touched = []

        # ---- 1. moves (paced) --------------------------------------
        first_move = True
        for mv in moves_s[series]:
            src_t, dst_t = "File:" + mv["from"], "File:" + mv["to"]
            tag = "move %s -> %s" % (mv["from"], mv["to"])
            src_live = live_text(src_t)
            dst_live = live_text(dst_t)
            already = (
                dst_live is not None
                and src_live is not None
                and src_live.startswith("#REDIRECT")
                and ("[[" + dst_t + "]]") in src_live
            )
            if already:
                log("SKIP already-moved " + tag)
                results["moves"].append((tag, "already"))
                continue
            if DRY:
                if src_live is not None and dst_live is None:
                    log("DRY would " + tag)
                    results["moves"].append((tag, "would-move"))
                else:
                    problem(
                        tag,
                        "unexpected state src=%s dst=%s"
                        % (src_live is not None, dst_live is not None),
                    )
                continue
            if not first_move:
                time.sleep(MOVE_PAUSE)
            first_move = False
            try:
                src = wiki_client().FilePage(site, mv["from"])
                dst = wiki_client().FilePage(site, mv["to"])
                if src.exists() and not dst.exists():
                    src.move(
                        "File:" + mv["to"],
                        reason=summaries["file_move_series"],
                        noredirect=False,
                    )
                    log("DONE " + tag)
                    results["moves"].append((tag, "moved"))
                    touched += [src_t, dst_t]
                elif not src.exists() and dst.exists():
                    log("SKIP already-moved " + tag)
                    results["moves"].append((tag, "already"))
                else:
                    problem(
                        tag,
                        "unexpected state src.exists=%s "
                        "dst.exists=%s" % (src.exists(), dst.exists()),
                    )
            except Exception as ex:
                problem(tag, "move failed: %r" % (ex,))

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
            try:
                page = wiki_client().FilePage(site, e["file"])
                page.text = e["planned_text"]
                page.save(summary=summaries[e["summary_key"]])
                log("DONE " + tag)
                results["en_edits"].append((tag, "edited"))
                touched.append(title)
            except Exception as ex:
                problem(tag, "edit failed: %r" % (ex,))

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
            try:
                page = wiki_client().FilePage(site, e["file"])
                page.text = e["planned_text"]
                page.save(summary=summaries[e["summary_key"]])
                log("DONE " + tag)
                results["standardized"].append((tag, "edited"))
                touched.append(title)
            except Exception as ex:
                problem(tag, "edit failed: %r" % (ex,))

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
            try:
                if not u["source_media"]:
                    raise RuntimeError("no source media URL in plan")
                path = curl_cached(u["source_media"], name)
                size = os.path.getsize(path)
                assert size > 0, "empty download"
                page = wiki_client().FilePage(site, name)
                page.upload(
                    path,
                    comment=summaries["post_upload"],
                    text=u["planned_text"],
                    ignore_warnings=True,
                )
                log("DONE %s (%d bytes)" % (tag, size))
                results["uploads"].append((tag, "uploaded"))
                touched.append("File:" + name)
            except Exception as ex:
                problem(tag, "upload failed: %r" % (ex,))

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
            try:
                page = wiki_client().Page(site, _FLAGS["smp_page"])
                fresh = page.text
                if fresh.count(old_chunk) != 1:
                    problem(tag, "row chunk not unique in fresh page text")
                    return
                page.text = fresh.replace(old_chunk, new_chunk)
                page.save(summary=summaries[summary_key])
                log("DONE " + tag)
                results["fixes" if kind == "link-fix" else "fills"].append(
                    (tag, "edited")
                )
                touched.append("Social Media Posts")
            except Exception as ex:
                problem(tag, "page edit failed: %r" % (ex,))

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
        if not DRY and touched:
            titles = list(dict.fromkeys(touched))
            try:
                for j in range(0, len(titles), _COMMON["wiki_batch_size"]):
                    req = site.simple_request(
                        action="purge",
                        titles="|".join(titles[j : j + _COMMON["wiki_batch_size"]]),
                    )
                    req.submit()
                log(f"purged {len(titles)} titles for {series} (batched)")
            except Exception as ex:
                problem("purge", f"{series}: purge failed: %r" % (ex,))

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
