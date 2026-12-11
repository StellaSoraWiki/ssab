#!/usr/bin/env python3
# SPDX-License-Identifier: CC0-1.0

"""Move every post file's "Retrieved from" line under a == Summary ==
heading.

Target shape:
    images:  {{Sticker}}...        (template line preserved as-is)
             <blank>
             == Summary ==
             Retrieved from <url>  (preserved exactly)
             [[Category:...]]      (all preserved, order unchanged)
    videos:  == Summary ==
             Retrieved from <url>
             [[Category:...]]

Restructuring only: no URL, category, or description changes; no file
is converted. Summary: file_move_source_under_summary from
edit-summaries.yaml, loaded fresh.

Phases: inventory -> classify -> apply -> verify. Checkpointed in
data/summary_restructure_state.json; resumable.
"""

import os
import re
import sys
import time

from core.storage import load_json, save_json
from core.wiki import API, SUMMARIES_PATH, session
from core.config import load_flags

_COMMON = load_flags("core/common")
# Settings for this restructuring pass, kept with the script.
_SETTINGS = {
    # Maximum seconds to wait for an individual page request.
    "page_timeout_seconds": 60,
    # Maximum seconds to wait for a batched request.
    "batch_timeout_seconds": 120,
    # Seconds to wait before retrying a save.
    "save_retry_pause_seconds": 2,
    # Seconds to wait between file summary updates.
    "write_pause_seconds": 1.0,
    # File extensions that identify videos.
    "video_extensions": [".mp4", ".webm", ".ogv", ".mov"],
}
_POSTS = load_flags("sources/posts")
STATE_NAME = "summary_restructure_state.json"
PLAN_NAME = "summary_restructure_plan.json"

VIDEO_EXTS = set(_SETTINGS["video_extensions"])
LANG_RE = re.compile(r"\b(EN|JP|KR|CN)\.[^.]+$")
TEMPLATE_RE = re.compile(r"^\{\{Sticker(\|[^{}]*)?\}\}$")
RETRIEVED_RE = re.compile(r"^Retrieved from \S+.*$")
CATEGORY_RE = re.compile(r"^\[\[Category:[^\]]+\]\]$")
MSUPLOAD_RE = re.compile(
    r"^File uploaded with MsUpload\s*(\[\[Category:[^\]]+\]\])?\s*$"
)
REDIRECT_RE = re.compile(r"^#REDIRECT\s*\[\[(?:File|Image):([^\]|]+)", re.IGNORECASE)

S = session()


def load_summary():
    text = SUMMARIES_PATH.read_text(encoding="utf-8")
    m = re.search(r'^file_move_source_under_summary:\s*"([^"]+)"', text, re.M)
    assert m, "file_move_source_under_summary missing from yaml"
    return m.group(1)


def norm(title):
    return title.replace("_", " ").strip()


# ---------------------------------------------------------------- inventory
def build_inventory():
    inv = set()

    def add(name):
        if name:
            inv.add(norm(name))

    smp_plan = load_json("smp_plan.json")
    for u in smp_plan.get("uploads", []):
        add(u.get("file"))
    for e in smp_plan.get("en_page_edits", []):
        add(e.get("file"))
    for s in smp_plan.get("standardize", []):
        add(s.get("file"))
    for mv in smp_plan.get("moves", []):
        add(mv.get("to"))

    ody_plan = load_json("odyssey_plan.json")
    for u in ody_plan.get("uploads", []):
        add(u.get("file"))
    for e in ody_plan.get("en_page_edits", []):
        add(e.get("file"))
    for mv in ody_plan.get("moves", []):
        add(mv.get("to"))

    cn_plan = load_json("cn_plan.json")
    for u in cn_plan.get("uploads", []):
        add(u.get("file"))

    cn_state = load_json("cn_apply_state.json")
    for name in cn_state.get("uploads", {}):
        add(name)

    cn_parent = load_json("cn_parent_state.json")
    for e in cn_parent.get("edits", []):
        if isinstance(e, dict):
            add(e.get("file") or e.get("title"))

    tracker = load_json("tracker_report.json")
    for p in tracker.get("processed", []):
        for f in p.get("files", []):
            add(f)
    for p in tracker.get("late_counterparts", []):
        for f in p.get("files", []):
            add(f)

    cn_resume = load_json("cn_resume_report.json")
    for key in ("uploaded_now", "already_done", "pre_existing"):
        for item in cn_resume.get(key, []) or []:
            if isinstance(item, str):
                add(item)
            elif isinstance(item, dict):
                add(item.get("file") or item.get("title"))

    # Confirm against the live wiki: file links on the two tables
    for page in (_POSTS["smp_page"], *_POSTS["series_pages"].values()):
        text = fetch_page_text(page)
        assert text is not None, f"could not fetch {page}"
        for m in re.finditer(r"\[\[(?:File|Image):([^\]|]+)", text):
            add(m.group(1))
    return sorted(inv)


# ---------------------------------------------------------------- fetching
def fetch_page_text(title):
    r = S.get(
        API,
        params={
            "action": "query",
            "prop": "revisions",
            "rvprop": "content",
            "rvslots": "main",
            "titles": title,
            "format": "json",
            "formatversion": "2",
        },
        timeout=_SETTINGS["page_timeout_seconds"],
    )
    r.raise_for_status()
    pages = r.json()["query"]["pages"]
    if not pages or pages[0].get("missing"):
        return None
    rev = pages[0].get("revisions")
    if not rev:
        return None
    return rev[0]["slots"]["main"]["content"]


def fetch_texts(titles):
    """titles: bare file names -> {title: text or None}"""
    out = {}
    titles = list(titles)
    batch_size = _COMMON["wiki_batch_size"]
    for i in range(0, len(titles), batch_size):
        batch = titles[i : i + batch_size]
        r = S.get(
            API,
            params={
                "action": "query",
                "prop": "revisions",
                "rvprop": "content",
                "rvslots": "main",
                "titles": "|".join("File:" + t for t in batch),
                "format": "json",
                "formatversion": "2",
            },
            timeout=_SETTINGS["batch_timeout_seconds"],
        )
        r.raise_for_status()
        q = r.json()["query"]
        normalized = {
            n["from"].removeprefix("File:"): n["to"].removeprefix("File:")
            for n in q.get("normalized", [])
        }
        by_title = {}
        for p in q["pages"]:
            t = p["title"].removeprefix("File:")
            if p.get("missing"):
                by_title[t] = None
            else:
                rev = p.get("revisions")
                by_title[t] = rev[0]["slots"]["main"]["content"] if rev else None
        for t in batch:
            key = normalized.get(t, t)
            out[t] = by_title.get(key)
    return out


# ---------------------------------------------------------------- parsing
def classify(title, text):
    """Return (status, expected_lines_or_None, detail).
    status: in_shape | needs_edit | exception | missing | redirect."""
    if text is None:
        return ("missing", None, "page does not exist")
    m = REDIRECT_RE.match(text.strip())
    if m:
        return ("redirect", None, norm(m.group(1)))
    lines = [ln.rstrip() for ln in text.split("\n")]
    while lines and lines[-1] == "":
        lines.pop()
    while lines and lines[0] == "":
        lines.pop(0)
    template = None
    retrieved = []
    cats = []
    others = []
    ms_embedded = []
    saw_ms = False
    for i, ln in enumerate(lines):
        if ln == "":
            continue
        if TEMPLATE_RE.match(ln):
            if i != 0 or template is not None:
                return ("exception", None, f"template line not unique/first: line {i}")
            template = ln
        elif RETRIEVED_RE.match(ln):
            retrieved.append(ln)
        elif CATEGORY_RE.match(ln):
            cats.append(ln)
        elif MSUPLOAD_RE.match(ln):
            saw_ms = True
            # MsUpload boilerplate prose: dropped in the restructure.
            # An embedded category is a real category of the file and
            # is preserved (as a normal category line) if not already
            # present standalone
            emb = MSUPLOAD_RE.match(ln).group(1)
            if emb:
                ms_embedded.append(emb)
        elif ln == "== Summary ==":
            others.append(ln)
        else:
            others.append(ln)
    for emb in ms_embedded:
        if emb not in cats:
            cats.append(emb)
    stray = [o for o in others if o != "== Summary =="]
    if stray:
        return ("exception", None, f"unrecognized content lines: {stray!r}")
    if len(retrieved) != 1:
        return ("exception", None, f"{len(retrieved)} Retrieved lines")
    ext = os.path.splitext(title)[1].lower()
    is_video = ext in VIDEO_EXTS
    if is_video and template is not None:
        return ("exception", None, "video file carries a template line")
    if template:
        expected = [template, "", "== Summary ==", retrieved[0]] + cats
    else:
        expected = ["== Summary ==", retrieved[0]] + cats
    note = "msupload-boilerplate" if saw_ms else ""
    if lines == expected:
        return ("in_shape", expected, note)
    return ("needs_edit", expected, note)


def lang_of(title):
    m = LANG_RE.search(title)
    return m.group(1) if m else "??"


def kind_of(title, template_present):
    ext = os.path.splitext(title)[1].lower()
    return "video" if ext in VIDEO_EXTS else "image"


# ---------------------------------------------------------------- phases
def phase_inventory_classify():
    summary = load_summary()
    print("summary:", summary)
    inv = build_inventory()
    print(f"inventory: {len(inv)} files")
    texts = fetch_texts(inv)
    # Resolve redirects one hop and fetch their targets too
    plan = {}
    extra = []
    for t in inv:
        status, expected, detail = classify(t, texts.get(t))
        plan[t] = {"status": status, "detail": detail, "expected": expected}
        if status == "redirect":
            extra.append(detail)
    extra = sorted(set(extra) - set(inv))
    if extra:
        print(f"redirect targets to add: {len(extra)}")
        etexts = fetch_texts(extra)
        for t in extra:
            status, expected, detail = classify(t, etexts.get(t))
            plan[t] = {"status": status, "detail": detail, "expected": expected}
    save_json(PLAN_NAME, plan)
    counts = {}
    for t, p in plan.items():
        counts[p["status"]] = counts.get(p["status"], 0) + 1
    print("classification:", counts)
    for t, p in sorted(plan.items()):
        if p["status"] in ("exception", "missing"):
            print(" ", p["status"].upper(), t, "--", p["detail"])
    return plan


def load_state():
    try:
        return load_json(STATE_NAME)
    except FileNotFoundError:
        return {}


def save_state(state):
    save_json(STATE_NAME, state)


def phase_apply():
    import pywikibot

    summary = load_summary()
    plan = load_json(PLAN_NAME)
    state = load_state()
    site = pywikibot.Site()
    todo = [
        t
        for t, p in sorted(plan.items())
        if p["status"] == "needs_edit" and state.get(t) != "done"
    ]
    print(f"to edit: {len(todo)}")
    for n, title in enumerate(todo, 1):
        expected_text = "\n".join(plan[title]["expected"])
        page = pywikibot.Page(site, "File:" + title)
        try:
            current = page.text
        except Exception as e:
            state[title] = f"failed: read error {e}"
            save_state(state)
            print(f"FAIL read {title}: {e}", flush=True)
            continue
        status, exp2, detail = classify(title, current)
        if status == "in_shape":
            state[title] = "done (already in shape at apply time)"
            save_state(state)
            print(f"[{n}/{len(todo)}] SKIP now-in-shape {title}", flush=True)
            continue
        if status != "needs_edit":
            state[title] = f"failed: reclassify {status} {detail}"
            save_state(state)
            print(f"FAIL reclassify {title}: {status} {detail}", flush=True)
            continue
        page.text = expected_text
        try:
            page.save(summary=summary)
        except Exception as e:
            state[title] = f"failed: save error {e}"
            save_state(state)
            print(f"FAIL save {title}: {e}", flush=True)
            time.sleep(_SETTINGS["save_retry_pause_seconds"])
            continue
        state[title] = "done"
        save_state(state)
        print(f"[{n}/{len(todo)}] SAVED {title}", flush=True)
        time.sleep(
            _SETTINGS["write_pause_seconds"]
        )  # pace under the 90 edits / 60 s server cap
    done = sum(1 for v in state.values() if v.startswith("done"))
    failed = {t: v for t, v in state.items() if v.startswith("failed")}
    print(f"apply finished: done={done} failed={len(failed)}")
    for t, v in failed.items():
        print("  FAILED", t, "--", v)


def phase_verify():
    plan = load_json(PLAN_NAME)
    titles = [t for t, p in plan.items() if p["status"] in ("needs_edit", "in_shape")]
    texts = fetch_texts(titles)
    bad = []
    ok = 0
    for t in titles:
        status, _, detail = classify(t, texts.get(t))
        if status == "in_shape":
            ok += 1
        else:
            bad.append((t, status, detail))
    print(f"verify: {ok}/{len(titles)} in target shape")
    for t, s, d in bad:
        print("  NOT-IN-SHAPE", t, s, d)
    return bad


if __name__ == "__main__":
    phase = sys.argv[1] if len(sys.argv) > 1 else "classify"
    if phase == "classify":
        phase_inventory_classify()
    elif phase == "apply":
        phase_apply()
    elif phase == "verify":
        phase_verify()
    else:
        sys.exit(f"unknown phase {phase}")
