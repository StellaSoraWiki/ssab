"""Apply the Stella Odyssey plan to the wiki.

Reads the dry-run plan (data/odyssey_plan.json) and rows
(data/odyssey_rows.json),
and applies, in order:

  1. file moves (redirect left behind)          file_move_series
  2. EN file page edits                          post_add_template_and_source
     - ep 17 (blank page): + sibling categories  file_add_template_and_categories
     - ep 8: source URL exactly once, own line (de-glued)
  3. standardize the 4 pre-existing JP/KR files  post_add_template_and_source
  4. JP/KR uploads (language category swapped)   post_upload
  5. Stella Odyssey page link fills              page_add_links
     + ep 16 EN link fix                         page_fix_link
  6. purge all touched pages (batched)
  7. live verification via the API

Summaries come only from edit-summaries.yaml (load_summaries); a missing
key stops the run. Idempotent: anything already in its target state is
skipped. Anything whose live state matches neither the expected current
state nor the target state is skipped and reported, never overwritten.
Every action is logged to ../pilot-apply.log.

Usage: python3 step5_apply.py [--dry-run]
"""

import json, os, sys, time

os.chdir(".")
from shared.wiki import load_summaries, live_text
from shared.media import curl_cached
from shared.storage import load_json
from shared.wiki import login_wiki, wiki_client
from shared.config import load_flags

WORK = "."
LOG_PATH = os.path.join(WORK, "pilot-apply.log")
DRY = "--dry-run" in sys.argv or not load_flags("posts")["switches"]["wiki_writes"]

REQUIRED_KEYS = (
    "file_move_series",
    "post_add_template_and_source",
    "file_add_template_and_categories",
    "post_upload",
    "page_add_links",
    "page_fix_link",
)

# Ep 17 sibling category set: every other EN-suffixed Odyssey episode file
# (eps 9, 10, 12-16) carries exactly these two categories.
EP17_CATS = ["[[Category:Stella Odyssey images]]", "[[Category:English images]]"]
EP8_URL = "https://x.com/StellaSoraEN/status/2073330991448445348"
EP8_FINAL = (
    "{{Sticker}}\nRetrieved from "
    + EP8_URL
    + "\n== Summary ==\n[[Category:Stella Odyssey images]]"
)
EP17_URL = "https://x.com/StellaSoraEN/status/2117814093570834577"
EP17_FINAL = "{{Sticker}}\nRetrieved from " + EP17_URL + "\n" + "\n".join(EP17_CATS)

LANG_CAT = {"JP": "[[Category:Japanese images]]", "KR": "[[Category:Korean images]]"}
EN_LANG_CAT = "[[Category:English images]]"

# Note: two newlines between the
# {{Sticker}} line and the Retrieved from line. Pages already written
# with the single-newline form are fixed with a follow-up edit using
# the current post_add_template_and_source summary.
NEW_SEP = "\n\n"
OLD_SEP = "\n"


def with_sep(text, sep):
    """Rebuild a standard-shape text with the given separator after
    the {{Sticker}} line."""
    assert text.startswith("{{Sticker}}\n")
    return "{{Sticker}}" + sep + text[len("{{Sticker}}\n") :]


# EP8_FINAL / EP17_FINAL above are the single-newline (old) forms; the
# corrected finals are derived from them with with_sep(..., NEW_SEP).

_log_fh = open(LOG_PATH, "a", encoding="utf-8")


def log(msg):
    line = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()) + " " + msg
    print(line, flush=True)
    _log_fh.write(line + "\n")
    _log_fh.flush()


def cat_lines(text):
    return [ln for ln in text.split("\n") if ln.startswith("[[Category:")]


def swapped_cats(cats, lang):
    return [LANG_CAT[lang] if c == EN_LANG_CAT else c for c in cats]


def build_finals(plan):
    """Return (en_finals, upload_finals).

    en_finals: episode -> {'file', 'current', 'final', 'summary_key'}
    upload_finals: file name -> {'episode', 'lang', 'source_post',
                                 'source_image', 'final', 'already_exists'}
    Upload/standardize texts derive their categories from the EN file's
    FINAL categories with the language category swapped, per the rulings.
    """
    en_finals = {}
    for e in plan["en_page_edits"]:
        ep = e["episode"]
        old_final = e["planned_text"]
        key = e["summary_key"]
        if ep == "8":
            old_final = EP8_FINAL
        if ep == "17":
            old_final = EP17_FINAL
            key = "file_add_template_and_categories"
        en_finals[ep] = {
            "file": e["file"],
            "current": e["current_text"],
            "final": with_sep(old_final, NEW_SEP),
            "old_final": old_final,
            "summary_key": key,
        }
    upload_finals = {}
    for u in plan["uploads"]:
        cats = swapped_cats(cat_lines(en_finals[u["episode"]]["final"]), u["lang"])
        old_text = (
            "{{Sticker}}\nRetrieved from "
            + u["source_post"]
            + "".join("\n" + c for c in cats)
        )
        upload_finals[u["file"]] = {
            "episode": u["episode"],
            "lang": u["lang"],
            "source_post": u["source_post"],
            "source_image": u["source_image"],
            "final": with_sep(old_text, NEW_SEP),
            "old_final": old_text,
            "already_exists": u["already_exists"],
        }
    return en_finals, upload_finals


def main():
    summaries = load_summaries()
    missing = [k for k in REQUIRED_KEYS if k not in summaries]
    if missing:
        log(
            "STOP: missing edit summaries in edit-summaries.yaml: " + ", ".join(missing)
        )
        return 1
    plan = load_json("odyssey_plan.json")
    rows = {r["episode"]: r for r in load_json("odyssey_rows.json")}
    en_finals, upload_finals = build_finals(plan)
    log("=== step5 apply start (dry-run=%s) ===" % DRY)
    log("ep17 categories used: " + " + ".join(EP17_CATS))

    site = wiki_client().Site()
    if not DRY:
        login_wiki(site)
    results = {
        "moves": [],
        "en_edits": [],
        "standardized": [],
        "uploads": [],
        "fills": [],
        "fix": [],
        "problems": [],
    }

    def problem(where, what):
        results["problems"].append((where, what))
        log("PROBLEM %s: %s" % (where, what))

    # ---- 1. moves ------------------------------------------------------
    for mv in plan["moves"]:
        src_t, dst_t = "File:" + mv["from"], "File:" + mv["to"]
        tag = "move %s -> %s" % (mv["from"], mv["to"])
        src_live = live_text(src_t)
        dst_live = live_text(dst_t)
        already_moved = (
            dst_live is not None
            and src_live is not None
            and src_live.startswith("#REDIRECT")
            and ("[[" + dst_t + "]]") in src_live
        )
        if already_moved:
            log(("DRY " if DRY else "SKIP ") + "already-moved " + tag)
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
        src = wiki_client().FilePage(site, mv["from"])
        dst = wiki_client().FilePage(site, mv["to"])
        try:
            if src.exists() and not dst.exists():
                # the API move action needs the full title incl. the
                # File: prefix, else it targets the main namespace and
                # fails with 'nonfilenamespace'.
                src.move(
                    "File:" + mv["to"],
                    reason=summaries["file_move_series"],
                    noredirect=False,
                )
                log("DONE " + tag)
                results["moves"].append((tag, "moved"))
            elif not src.exists() and dst.exists():
                log("SKIP already-moved " + tag)
                results["moves"].append((tag, "already"))
            else:
                problem(
                    tag,
                    "unexpected state src.exists=%s dst.exists=%s"
                    % (src.exists(), dst.exists()),
                )
        except Exception as ex:
            problem(tag, "move failed: %r" % (ex,))

    # ---- 2. EN file edits ----------------------------------------------
    move_src = {mv["to"]: mv["from"] for mv in plan["moves"]}
    for ep, e in en_finals.items():
        title = "File:" + e["file"]
        tag = "en-edit ep%s %s" % (ep, e["file"])
        live = live_text(title)
        if live is None and DRY and e["file"] in move_src:
            # dry-run only: the move has not happened, so the target does
            # not exist yet; validate against the source title instead.
            live = live_text("File:" + move_src[e["file"]])
        if live == e["final"]:
            log("SKIP already-done " + tag)
            results["en_edits"].append((tag, "already"))
            continue
        if live == e["current"]:
            key, action = e["summary_key"], "edited"
        elif live == e["old_final"]:
            # written earlier in this run with the single-newline form:
            # follow-up fix to the two-newline form ,
            # summary per the correction: post_add_template_and_source.
            key, action = "post_add_template_and_source", "fixed-up"
        else:
            problem(
                tag,
                "live text matches neither expected current nor "
                "final; not overwriting. live=%r" % (live,),
            )
            continue
        if DRY:
            log("DRY would %s %s" % (action, tag))
            results["en_edits"].append((tag, "would-" + action))
            continue
        try:
            page = wiki_client().FilePage(site, e["file"])
            page.text = e["final"]
            page.save(summary=summaries[key])
            log("DONE %s %s" % (action, tag))
            results["en_edits"].append((tag, action))
        except Exception as ex:
            problem(tag, "edit failed: %r" % (ex,))

    # ---- 3. standardize the 4 pre-existing JP/KR files ------------------
    for name, u in upload_finals.items():
        if not u["already_exists"]:
            continue
        title = "File:" + name
        tag = "standardize %s" % name
        live = live_text(title)
        if live == u["final"]:
            log("SKIP already-done " + tag)
            results["standardized"].append((tag, "already"))
            continue
        expected_old = (
            "== Summary ==\nRetrieved from "
            + u["source_post"]
            + "[[Category:Stella Odyssey images]]"
        )
        if live == expected_old:
            action = "edited"
        elif live == u["old_final"]:
            action = "fixed-up"
        else:
            problem(
                tag,
                "live text is neither the known old form nor the "
                "final; not overwriting. live=%r" % (live,),
            )
            continue
        if DRY:
            log("DRY would %s %s" % (action, tag))
            results["standardized"].append((tag, "would-" + action))
            continue
        try:
            page = wiki_client().FilePage(site, name)
            page.text = u["final"]
            page.save(summary=summaries["post_add_template_and_source"])
            log("DONE %s %s" % (action, tag))
            results["standardized"].append((tag, action))
        except Exception as ex:
            problem(tag, "edit failed: %r" % (ex,))

    # ---- 4. JP/KR uploads ------------------------------------------------
    for name, u in upload_finals.items():
        if u["already_exists"]:
            continue
        tag = "upload %s" % name
        live = live_text("File:" + name)
        if live == u["final"]:
            log("SKIP already-done " + tag)
            results["uploads"].append((tag, "already"))
            continue
        if live == u["old_final"]:
            # uploaded earlier in this run with the single-newline form:
            # follow-up fix to the two-newline form .
            if DRY:
                log("DRY would update file page " + tag)
                results["uploads"].append((tag, "would-fixed-up"))
                continue
            try:
                page = wiki_client().FilePage(site, name)
                page.text = u["final"]
                page.save(summary=summaries["post_add_template_and_source"])
                log("DONE fixed-up " + tag)
                results["uploads"].append((tag, "fixed-up"))
            except Exception as ex:
                problem(tag, "fix-up edit failed: %r" % (ex,))
            continue
        if live is not None:
            problem(
                tag,
                "file exists with unexpected text; not touching. " "live=%r" % (live,),
            )
            continue
        if DRY:
            log("DRY would " + tag + " <- " + u["source_image"])
            results["uploads"].append((tag, "would-upload"))
            continue
        try:
            path = curl_cached(u["source_image"], name)
            assert os.path.getsize(path) > 0, "empty download"
            page = wiki_client().FilePage(site, name)
            page.upload(
                path,
                comment=summaries["post_upload"],
                text=u["final"],
                ignore_warnings=True,
            )
            log("DONE " + tag)
            results["uploads"].append((tag, "uploaded"))
        except Exception as ex:
            problem(tag, "upload failed: %r" % (ex,))

    # ---- 5. Stella Odyssey page edits ------------------------------------
    fills = {f["episode"]: f for f in plan["page_link_fills"]}

    def page_lines():
        return live_text("Stella Odyssey").split("\n")

    def find_preview(lines, preview):
        hits = [i for i, ln in enumerate(lines) if ("[[File:" + preview) in ln]
        return hits

    for ep, f in fills.items():
        row = rows[ep]
        preview = row["preview_file"]
        en_url = row["links"]["EN"]
        tag = "link-fill ep%s" % ep
        lines = page_lines()
        hits = find_preview(lines, preview)
        if len(hits) != 1:
            problem(tag, "preview line found %d times" % len(hits))
            continue
        i = hits[0]
        links_line = lines[i - 1]
        expected = "|[" + en_url + "]" if ep == "17" else "|[" + en_url + " EN]"
        filled = expected + f["add"]["JP"] + f["add"]["KR"]
        # ep 16's row was filled in run 1 and its EN link then fixed, so
        # its already-filled line carries the corrected EN URL.
        filled_variants = {filled}
        if ep == "16":
            filled_variants.add(
                filled.replace(
                    "https://x.com/StellaSoraEN/status/2106670671246074186",
                    "https://x.com/StellaSoraEN/status/2114280806634176719",
                )
            )
        if links_line in filled_variants:
            log("SKIP already-done " + tag)
            results["fills"].append((tag, "already"))
            continue
        if links_line != expected:
            problem(
                tag, "links line mismatch. live=%r expected=%r" % (links_line, expected)
            )
            continue
        if DRY:
            log("DRY would " + tag)
            results["fills"].append((tag, "would-edit"))
            continue
        try:
            page = wiki_client().Page(site, "Stella Odyssey")
            text = page.text
            old_block = links_line + "\n" + lines[i]
            new_block = filled + "\n" + lines[i]
            if text.count(old_block) != 1:
                problem(tag, "row block not unique in fresh page text")
                continue
            page.text = text.replace(old_block, new_block)
            page.save(summary=summaries["page_add_links"])
            log("DONE " + tag)
            results["fills"].append((tag, "edited"))
        except Exception as ex:
            problem(tag, "edit failed: %r" % (ex,))

    # ep 16 EN link fix (its own edit, page_fix_link)
    tag = "ep16-link-fix"
    wrong = "https://x.com/StellaSoraEN/status/2106670671246074186"
    right = "https://x.com/StellaSoraEN/status/2114280806634176719"
    lines = page_lines()
    hits = find_preview(lines, rows["16"]["preview_file"])
    if len(hits) != 1:
        problem(tag, "preview line found %d times" % len(hits))
    else:
        i = hits[0]
        links_line = lines[i - 1]
        if right in links_line:
            log("SKIP already-done " + tag)
            results["fix"].append((tag, "already"))
        elif wrong not in links_line:
            problem(tag, "links line has neither wrong nor right URL: %r" % links_line)
        elif DRY:
            log("DRY would " + tag)
            results["fix"].append((tag, "would-edit"))
        else:
            try:
                page = wiki_client().Page(site, "Stella Odyssey")
                text = page.text
                old_block = links_line + "\n" + lines[i]
                new_block = links_line.replace(wrong, right) + "\n" + lines[i]
                if text.count(old_block) != 1:
                    problem(tag, "row block not unique in fresh page text")
                else:
                    page.text = text.replace(old_block, new_block)
                    page.save(summary=summaries["page_fix_link"])
                    log("DONE " + tag)
                    results["fix"].append((tag, "edited"))
            except Exception as ex:
                problem(tag, "edit failed: %r" % (ex,))

    # ---- 6. purge ---------------------------------------------------------
    if not DRY:
        titles = (
            ["Stella Odyssey"]
            + ["File:" + e["file"] for e in en_finals.values()]
            + ["File:" + mv["from"] for mv in plan["moves"]]
            + ["File:" + n for n in upload_finals]
        )
        titles = list(dict.fromkeys(titles))
        try:
            for j in range(0, len(titles), 50):
                req = site.simple_request(
                    action="purge", titles="|".join(titles[j : j + 50])
                )
                req.submit()
            log("purged %d titles (batched)" % len(titles))
        except Exception as ex:
            problem("purge", "purge failed: %r" % (ex,))

    # ---- 7. verify ---------------------------------------------------------
    log("--- verification ---")
    v = {"en_ok": 0, "redir_ok": 0, "jpk_ok": 0}
    for ep, e in en_finals.items():
        live = live_text("File:" + e["file"])
        if live == e["final"]:
            v["en_ok"] += 1
        else:
            problem("verify", "EN ep%s %s text mismatch" % (ep, e["file"]))
    for mv in plan["moves"]:
        live = live_text("File:" + mv["from"])
        if (
            live is not None
            and live.startswith("#REDIRECT")
            and ("[[" + "File:" + mv["to"] + "]]") in live
        ):
            v["redir_ok"] += 1
        else:
            problem(
                "verify",
                "old name %s is not a redirect to %s: %r"
                % (mv["from"], mv["to"], live),
            )
    for name, u in upload_finals.items():
        live = live_text("File:" + name)
        if live == u["final"]:
            v["jpk_ok"] += 1
        else:
            problem("verify", "JP/KR %s text mismatch. live=%r" % (name, live))
    page = live_text("Stella Odyssey")
    page_rows_ok = 0
    match = load_json("odyssey_match.json")
    by_ep = {}
    for m in (match if isinstance(match, list) else match.get("rows", [])):
        by_ep[m.get("episode")] = m
    for ep, row in rows.items():
        # EN/JP/KR links present for this row if all three post IDs of the
        # episode appear on the page (compared by ID: some rows write the
        # EN link in the generic post URL form instead of the account form).
        ids = []
        m = by_ep.get(ep)
        if m:
            for lang in ("EN", "JP", "KR"):
                entry = m.get(lang.lower()) or m.get(lang) or {}
                if isinstance(entry, dict):
                    u = entry.get("post_url") or entry.get("url")
                else:
                    u = entry
                if u:
                    ids.append(u.rstrip("/").rsplit("/", 1)[-1])
        if len(ids) == 3 and all(("status/" + i) in page for i in ids):
            page_rows_ok += 1
        else:
            problem("verify", "page row ep%s lacks some of EN/JP/KR links" % ep)
    if "2114280806634176719" in page and page.count("2106670671246074186") == 1:
        log("verify: ep16 EN link fixed; ep15 link intact (1 occurrence)")
    else:
        problem(
            "verify",
            "ep16/ep15 link state unexpected: count(wrong)=%d"
            % page.count("2106670671246074186"),
        )
    log(
        "verify counts: EN files ok %d/18, redirects ok %d/10, "
        "JP/KR files ok %d/36, page rows with EN/JP/KR %d/18"
        % (v["en_ok"], v["redir_ok"], v["jpk_ok"], page_rows_ok)
    )
    log("problems: %d" % len(results["problems"]))
    for where, what in results["problems"]:
        log("  PROBLEM %s: %s" % (where, what))
    log("=== step5 apply end ===")
    return 0 if not results["problems"] else 2


if __name__ == "__main__":
    sys.exit(main())
