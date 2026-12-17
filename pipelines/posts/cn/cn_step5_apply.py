# SPDX-License-Identifier: CC0-1.0

"""Apply the Chinese-language post plan to the wiki.

The workflow verifies file identity against the signature store before
uploading, checks live page text before edits, and checkpoints completed
work. Unexpected page states are reported and skipped. All wiki writes
go through the core publisher: this step classifies each item against
the live wiki and hands the writes to the publisher as plan items.

Usage: python3 cn_step5_apply.py [--apply] [--verify-only]

Without --apply the step plans only and writes nothing to the wiki.
"""

import json, os, re, subprocess, sys, time
from core import wikitext
from core.cli import apply_parser, writes_enabled
from core.contracts import FileUploadItem, PageEditItem
from core.http import bilibili_ua
from core.publisher import Publisher
from core.wiki import load_summaries, api_get, live_text
from core.config import ROOT
from core.media import CACHE
from core.storage import load_json, save_json

from core.config import load_flags

_COMMON = load_flags("core/common")
_FLAGS = load_flags("sources/posts")


def _bilibili_flags():
    """Load the Bilibili settings when a step first needs them, so
    importing this module does not require the scraper settings."""
    return load_flags("connectors/bilibili")


LOG_PATH = _FLAGS["cn_log_path"]
PLAN_NAME = _FLAGS["cn_plan_record"]
STATE_NAME = _FLAGS["cn_state_record"]
# No environment override here, unlike the tracker: the CN
# apply always runs the flagged worker path
SIGMATCH = ROOT / load_flags("core/sigmatch")["binary_path"]
# Plan by default; main() clears this only for --apply with the
# wiki_writes kill switch on
DRY = True
VERIFY_ONLY = False
REQUIRED_KEYS = tuple(_FLAGS["cn_required_summary_keys"])
EN_LANG_CAT = "[[Category:English images]]"
CN_LANG_CAT = "[[Category:Chinese images]]"
WRITE_PAUSE = _FLAGS["cn_write_pause_seconds"]
MISTI_116 = "Misti's Investigation Journal#116"
SHARED_POST = "1228462010090389505"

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


def live_texts(titles):
    """Batch-fetch page texts: {title: text or None}."""
    out = {}
    for j in range(0, len(titles), 50):
        chunk = titles[j : j + 50]
        r = api_get(
            {
                "action": "query",
                "titles": "|".join(chunk),
                "prop": "revisions",
                "rvprop": "content",
                "rvslots": "main",
            }
        )
        for page in r["query"]["pages"]:
            if "revisions" in page:
                out[page["title"]] = page["revisions"][0]["slots"]["main"]["content"]
            else:
                out[page["title"]] = None
    return out


def cat_lines(text):
    if text is None:
        return None
    return wikitext.category_links(text)


def swapped_cats(cats):
    return [CN_LANG_CAT if c == EN_LANG_CAT else c for c in cats]


# ---------------------------------------------------------------- plan


def build_plan():
    cm = load_json("cn_match.json")
    pool = {p["id"]: p for p in load_json("cn_posts_bilibili.json")["CN"]}
    smp_plan = load_json("smp_plan.json")
    ody_plan = load_json("odyssey_plan.json")
    tracker = load_json("tracker_report.json")

    # EN files per row: migration plans first, tracker rows after
    en_files = {}
    for e in smp_plan["en_page_edits"]:
        en_files.setdefault(e["row_id"], []).append(e["file"])
    for mv in smp_plan["moves"]:
        # The SMP move list also holds JP/KR standardize moves; only
        # EN file renames belong in a row's EN file list
        if " EN." not in mv["to"]:
            continue
        lst = en_files.setdefault(mv["row_id"], [])
        if mv["to"] not in lst:
            lst.insert(0, mv["to"])
    for u in smp_plan["uploads"]:
        if u["lang"] == "EN":
            lst = en_files.setdefault(u["row_id"], [])
            if u["file"] not in lst:
                lst.append(u["file"])
    for e in ody_plan["en_page_edits"]:
        rid = "Stella Odyssey#" + e["episode"]
        en_files.setdefault(rid, []).append(e["file"])
    for u in ody_plan["uploads"]:
        if u["lang"] == "EN":
            rid = "Stella Odyssey#" + u["episode"]
            lst = en_files.setdefault(rid, [])
            if u["file"] not in lst:
                lst.append(u["file"])
    for p in tracker["processed"]:
        en = [f for f in p["files"] if " EN." in f]
        if not en:
            continue
        for r in cm["rows"]:
            if (
                r["series"] == p["series"]
                and r["title"] == p["title"]
                and r["row_id"] not in en_files
            ):
                en_files[r["row_id"]] = en

    # Live EN categories per file
    all_en = sorted({f for lst in en_files.values() for f in lst})
    texts = live_texts(["File:" + f for f in all_en])
    en_cats = {}
    for f in all_en:
        en_cats[f] = cat_lines(texts.get("File:" + f))

    uploads, edits, notes = [], [], []
    for r in cm["rows"]:
        rid, page = r["row_id"], r["page"]
        base = {
            "row_id": rid,
            "page": page,
            "series": r["series"],
            "title": r["title"],
            "preview_file": r["preview_file"],
        }
        # Select the post assigned to this row
        cn = None
        adopted = False
        if rid == MISTI_116:
            cn = None  # ruling 3: CN-missing despite the shared claim
        elif r["status"] == "matched":
            c = r["cn"]
            cn = {
                "post_id": c["post_id"],
                "url": c["url"],
                "images": c["images"],
                "image_index": c["image_index"],
                "timestamp_ms": c["timestamp_ms"],
            }
        elif r["status"] == "anchor_unverified":
            fb = r["fallback_candidates"][0]
            rec = pool[fb["post_id"]]
            cn = {
                "post_id": rec["id"],
                "url": rec["url"],
                "images": rec["images"],
                "image_index": fb["image_index"],
                "timestamp_ms": rec["timestamp_ms"],
            }
            adopted = True
        if cn is None:
            # CN-missing: the only table action is the #116 removal
            if rid == MISTI_116 and r["table_cn_link"]:
                edits.append(
                    dict(
                        base,
                        kind="remove",
                        from_url=r["table_cn_link"],
                        to_url=None,
                        summary_key=_FLAGS["summary_keys"]["page_fix_link"],
                    )
                )
            continue

        # Uploads: one CN file per EN file, mirroring EN numbering
        efs = en_files.get(rid)
        if not efs:
            notes.append(
                (rid, "no EN file known; cannot derive CN " "file name/categories")
            )
            continue
        for k, ef in enumerate(efs):
            if " EN." not in ef:
                notes.append((rid, "non-EN file %s in EN file list; " "skipped" % ef))
                continue
            if k == 0:
                img_idx = cn["image_index"]
            else:
                img_idx = k  # EN extra #k mirrors post image #k
            if img_idx >= len(cn["images"]):
                notes.append(
                    (
                        rid,
                        "EN extra %s has no CN counterpart "
                        "image; skipped for this row" % ef,
                    )
                )
                continue
            img_url = cn["images"][img_idx]
            ext = "." + img_url.rsplit(".", 1)[-1].split("?")[0].lower()
            name = re.sub(r" EN(\.[^.]+)$", r" CN\1", ef)
            name = re.sub(r"\.[^.]+$", ext, name)
            cats = swapped_cats(en_cats.get(ef) or [])
            text = (
                "{{Sticker}}\n\n== Summary ==\nRetrieved from "
                + cn["url"]
                + "".join("\n" + c for c in cats)
            )
            uploads.append(
                dict(
                    base,
                    file=name,
                    en_file=ef,
                    post_id=cn["post_id"],
                    image_index=img_idx,
                    image_url=img_url,
                    timestamp_ms=cn["timestamp_ms"],
                    planned_text=text,
                )
            )

        # Table link action
        table = r["table_cn_link"]
        if adopted:
            edits.append(
                dict(
                    base,
                    kind="fix",
                    from_url=table,
                    to_url=cn["url"],
                    summary_key=_FLAGS["summary_keys"]["page_fix_link"],
                )
            )
        elif table is None:
            edits.append(
                dict(
                    base,
                    kind="fill",
                    from_url=None,
                    to_url=cn["url"],
                    summary_key=_FLAGS["summary_keys"]["page_add_links"],
                )
            )
        elif table != cn["url"]:
            notes.append(
                (
                    rid,
                    "table CN link %s != matched %s; not "
                    "touched (unexpected)" % (table, cn["url"]),
                )
            )

    plan = {"uploads": uploads, "page_edits": edits, "notes": notes}
    plan_path = save_json(PLAN_NAME, plan)
    log(
        "plan built: %d uploads, %d page edits, %d notes -> %s"
        % (len(uploads), len(edits), len(notes), plan_path)
    )
    for rid, what in notes:
        log("NOTE %s: %s" % (rid, what))
    return plan


# ------------------------------------------------------------- media


def media_path(image_url):
    """Local path of a pool image in the cache; download with
    Bilibili headers if the Go ingest did not already fetch it."""
    name = "img_" + image_url.rsplit("/", 1)[-1]
    CACHE.mkdir(parents=True, exist_ok=True)
    dest = str(CACHE / name)
    if os.path.exists(dest) and os.path.getsize(dest) > 0:
        return dest
    r = subprocess.run(
        [
            "curl",
            "-s",
            "-m",
            str(_COMMON["download_timeout_seconds"]),
            "-A",
            bilibili_ua(),
            "-H",
            "Referer: " + _bilibili_flags()["referer"],
            "-o",
            dest,
            image_url,
        ],
        capture_output=True,
    )
    if r.returncode != 0 or not os.path.exists(dest) or os.path.getsize(dest) == 0:
        raise RuntimeError("download failed %s rc=%d" % (image_url, r.returncode))
    return dest


def identity_ok(path, post_id, image_index, timestamp_ms):
    """Verify via the Go sigmatch store: the top candidate for this
    file must be exactly (CN, post_id, image_index) at distance ~0."""
    r = subprocess.run(
        [
            SIGMATCH,
            "match",
            "--image",
            path,
            "--corpus",
            "CN",
            "--around",
            str(timestamp_ms),
            "--limit",
            "1",
        ],
        capture_output=True,
        text=True,
        timeout=_COMMON["download_timeout_seconds"],
    )
    if r.returncode != 0:
        raise RuntimeError("sigmatch failed: %s" % r.stderr[:200])
    cands = json.loads(r.stdout).get("candidates") or []
    if not cands:
        return False
    top = cands[0]
    return (
        top["post_id"] == post_id
        and top["image_index"] == image_index
        and top["distance"] <= 1.0
    )


# ------------------------------------------------- SMP table blocks
# (find_row_block / block_links / rebuild_block follow
# scripts/smp_step5_apply.py exactly.)


def is_link_line(line):
    return line == "|" or line.startswith("|[") or line.startswith("[")


def find_row_block(lines, preview):
    hits = [i for i, ln in enumerate(lines) if ("[[File:" + preview) in ln]
    if len(hits) != 1:
        return None, None
    i = hits[0]
    j = i - 1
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
    order = ["EN", "JP", "KR", "CN"]
    items = [f"[{links[l]} {l}]" for l in order if l in links]
    trailing_blank = bool(block) and block[-1] == ""
    core = block[:-1] if trailing_blank else block
    if len(core) == 1 or core[0].startswith("|["):
        out = ["|" + " ".join(items)]
    else:
        for ln in core[1:]:
            if not (ln.startswith("[") and ln.endswith("]")):
                return None
        if core[0] not in ("|",):
            return None
        out = ["|"] + items
    return out + ([""] if trailing_blank else [])


# ---------------------------------------------------------------- state


def load_state():
    try:
        return load_json(STATE_NAME)
    except FileNotFoundError:
        return {"uploads": {}, "edits": {}}


def save_state(state):
    save_json(STATE_NAME, state)


# ---------------------------------------------------------------- apply


def smp_mutate(edit):
    """Return a mutate(block) -> (new_block, changed) | (None, False)
    for a Social Media Posts links block."""
    kind, frm, to = edit["kind"], edit["from_url"], edit["to_url"]

    def mutate(block):
        links = block_links(block)
        cur = links.get("CN")
        if kind == "fill":
            if cur == to:
                return block, False
            if cur is not None:
                return None, False
            new = dict(links)
            new["CN"] = to
        elif kind == "fix":
            if cur == to:
                return block, False
            if cur != frm:
                return None, False
            new = dict(links)
            new["CN"] = to
        elif kind == "remove":
            if cur is None:
                return block, False
            if cur != frm:
                return None, False
            new = dict(links)
            del new["CN"]
        else:
            return None, False
        nb = rebuild_block(block, new)
        return (nb, True) if nb is not None else (None, False)

    return mutate


def apply_smp_edit(publisher, edit, results, problem):
    row = edit
    tag = "smp-%s %s" % (edit["kind"], edit["row_id"])
    text = live_text("Social Media Posts")
    lines = text.split("\n")
    start, pi = find_row_block(lines, row["preview_file"])
    if start is None:
        problem(tag, "row block not found or malformed")
        return False
    block = lines[start:pi]
    new_block, changed = smp_mutate(edit)(block)
    if new_block is None:
        problem(tag, "block has unexpected content; not editing")
        return False
    if not changed:
        log("SKIP already-done " + tag)
        results["edits"].append((tag, "already"))
        return True
    old_chunk = "\n".join(block + [lines[pi]])
    new_chunk = "\n".join(new_block + [lines[pi]])
    if text.count(old_chunk) != 1:
        problem(tag, "row chunk not unique in page text")
        return False
    if DRY:
        log("DRY would " + tag)
        results["edits"].append((tag, "would-edit"))
        return True
    item = PageEditItem(
        title="Social Media Posts",
        text=text.replace(old_chunk, new_chunk),
        base_text=text,
        summary_key=edit["summary_key"],
        tag=tag,
    )
    (ok,) = publisher.apply_page_edits([item])
    if not ok:
        return False
    log("DONE " + tag)
    results["edits"].append((tag, "edited"))
    time.sleep(WRITE_PAUSE)
    return True


def apply_ody_edit(publisher, edit, results, problem):
    """Stella Odyssey rows keep all links on the single line directly
    above the preview line: |[EN][JP][KR] -> append [CN]."""
    tag = "ody-%s %s" % (edit["kind"], edit["row_id"])
    if edit["kind"] != "fill":
        problem(tag, "unexpected Odyssey edit kind %s" % edit["kind"])
        return False
    text = live_text("Stella Odyssey")
    lines = text.split("\n")
    hits = [i for i, ln in enumerate(lines) if ("[[File:" + edit["preview_file"]) in ln]
    if len(hits) != 1:
        problem(tag, "preview line found %d times" % len(hits))
        return False
    i = hits[0]
    links_line = lines[i - 1]
    links = {}
    for url, label in wikitext.external_links(links_line):
        label = label.strip()
        if label and label not in ("EN", "JP", "KR", "CN"):
            continue
        if label:
            links[label] = url
        elif "bilibili.com" in url:
            links["CN"] = url
        elif "StellaSoraEN" in url:
            links["EN"] = url  # ep 17's EN link carries no label
    cur = links.get("CN")
    if cur == edit["to_url"]:
        log("SKIP already-done " + tag)
        results["edits"].append((tag, "already"))
        return True
    if cur is not None or not links_line.startswith("|[") or "EN" not in links:
        problem(tag, "links line in unexpected state: %r" % links_line)
        return False
    new_line = links_line + "[%s CN]" % edit["to_url"]
    old_chunk = links_line + "\n" + lines[i]
    new_chunk = new_line + "\n" + lines[i]
    if text.count(old_chunk) != 1:
        problem(tag, "row chunk not unique in page text")
        return False
    if DRY:
        log("DRY would " + tag)
        results["edits"].append((tag, "would-edit"))
        return True
    item = PageEditItem(
        title="Stella Odyssey",
        text=text.replace(old_chunk, new_chunk),
        base_text=text,
        summary_key=edit["summary_key"],
        tag=tag,
    )
    (ok,) = publisher.apply_page_edits([item])
    if not ok:
        return False
    log("DONE " + tag)
    results["edits"].append((tag, "edited"))
    time.sleep(WRITE_PAUSE)
    return True


def apply_upload(publisher, u, results, problem):
    name = u["file"]
    tag = "upload %s" % name
    live = live_text("File:" + name)
    if live == u["planned_text"]:
        log("SKIP already-done " + tag)
        results["uploads"].append((tag, "already"))
        return True
    if live is not None:
        problem(
            tag, "file exists with unexpected text; not touching. " "live=%r" % (live,)
        )
        return False
    try:
        path = media_path(u["image_url"])
        size = os.path.getsize(path)
        assert size > 0, "empty media file"
        if not identity_ok(path, u["post_id"], u["image_index"], u["timestamp_ms"]):
            problem(
                tag,
                "sigmatch identity check failed for %s "
                "(post %s image %d)" % (path, u["post_id"], u["image_index"]),
            )
            return False
    except Exception as ex:
        problem(tag, "media prep failed: %r" % (ex,))
        return False
    if DRY:
        log("DRY would %s (%d bytes, identity ok)" % (tag, size))
        results["uploads"].append((tag, "would-upload"))
        return True
    item = FileUploadItem(
        file=name,
        source_url=u["image_url"],
        text=u["planned_text"],
    )
    status = publisher.apply_file_uploads([item])[name]
    if status == "uploaded":
        log("DONE " + tag)
        results["uploads"].append((tag, "uploaded"))
        time.sleep(WRITE_PAUSE)
        return True
    if status == "already":
        log("SKIP already-done " + tag)
        results["uploads"].append((tag, "already"))
        return True
    if status == "standardized":
        log("DONE " + tag)
        results["uploads"].append((tag, "uploaded"))
        return True
    return False


# -------------------------------------------------------------- verify


def verify(plan, problem):
    log("--- verification ---")
    v = {"files_ok": 0, "files_total": 0, "rows_ok": 0, "rows_total": 0}
    by_series = {}
    titles = ["File:" + u["file"] for u in plan["uploads"]]
    texts = live_texts(titles)
    for u in plan["uploads"]:
        v["files_total"] += 1
        if texts.get("File:" + u["file"]) == u["planned_text"]:
            v["files_ok"] += 1
            by_series[u["series"]] = by_series.get(u["series"], 0) + 1
        else:
            problem("verify", "file %s text mismatch" % u["file"])
    log(
        "files verified: %d/%d; per series: %s"
        % (v["files_ok"], v["files_total"], by_series)
    )

    expected = {}
    for u in plan["uploads"]:
        expected[u["row_id"]] = (
            _bilibili_flags()["post_base"].rstrip("/") + "/" + u["post_id"]
        )
    cm = load_json("cn_match.json")
    pages = {p: live_text(p) for p in ("Social Media Posts", "Stella Odyssey")}
    for r in cm["rows"]:
        rid = r["row_id"]
        want = expected.get(rid)  # None = no CN link expected
        text = pages[r["page"]]
        lines = text.split("\n")
        if r["page"] == "Social Media Posts":
            start, pi = find_row_block(lines, r["preview_file"])
            if start is None:
                problem("verify", "%s row block not found" % rid)
                continue
            got = block_links(lines[start:pi]).get("CN")
        else:
            hits = [
                i for i, ln in enumerate(lines) if ("[[File:" + r["preview_file"]) in ln
            ]
            if len(hits) != 1:
                problem("verify", "%s preview found %d times" % (rid, len(hits)))
                continue
            pairs = wikitext.external_links(lines[hits[0] - 1])
            linkmap = {}
            for url, label in pairs:
                label = label.strip()
                if label and label not in ("EN", "JP", "KR", "CN"):
                    continue
                if label:
                    linkmap[label] = url
                elif "bilibili.com" in url:
                    linkmap["CN"] = url
            got = linkmap.get("CN")
        v["rows_total"] += 1
        if got == want:
            v["rows_ok"] += 1
        else:
            problem("verify", "%s CN link: live=%r expected=%r" % (rid, got, want))
    log("rows verified: %d/%d" % (v["rows_ok"], v["rows_total"]))
    return v


# ---------------------------------------------------------------- main


def main(argv=None):
    global DRY, VERIFY_ONLY
    parser = apply_parser("Apply the Chinese-language post plan")
    parser.add_argument(
        "--verify-only",
        action="store_true",
        help="verify the live wiki state and write nothing",
    )
    args = parser.parse_args(argv)
    DRY = not writes_enabled(
        args, load_flags("sources/posts")["switches"]["wiki_writes"]
    )
    VERIFY_ONLY = args.verify_only
    summaries = load_summaries()
    missing = [k for k in REQUIRED_KEYS if k not in summaries]
    if missing:
        log("STOP: missing edit summaries: " + ", ".join(missing))
        return 1
    plan = build_plan()
    results = {"uploads": [], "edits": [], "problems": []}

    def problem(where, what):
        results["problems"].append((where, what))
        log("PROBLEM %s: %s" % (where, what))

    if VERIFY_ONLY:
        verify(plan, problem)
        log("problems: %d" % len(results["problems"]))
        return 0 if not results["problems"] else 2

    log("=== cn step5 apply start (dry-run=%s) ===" % DRY)
    publisher = Publisher(
        summaries,
        REQUIRED_KEYS,
        file_exists=file_exists,
        apply_link_edit=lambda *args: None,
        page_text=live_text,
        download=lambda url, name: media_path(url),
        dry_run=DRY,
        on_exception=problem,
        log=lambda message: None,
    )
    state = load_state()

    for u in plan["uploads"]:
        ok = apply_upload(publisher, u, results, problem)
        if ok and not DRY:
            state["uploads"][u["file"]] = "done"
            save_state(state)

    for edit in plan["page_edits"]:
        if edit["page"] == "Social Media Posts":
            ok = apply_smp_edit(publisher, edit, results, problem)
        else:
            ok = apply_ody_edit(publisher, edit, results, problem)
        if ok and not DRY:
            state["edits"][edit["row_id"]] = edit["kind"]
            save_state(state)

    if not DRY and publisher.touched:
        count = len(dict.fromkeys(publisher.touched))
        publisher.purge()
        log("purged %d titles (batched)" % count)

    if not DRY:
        verify(plan, problem)

    from collections import Counter

    log("--- apply summary ---")
    for k in ("uploads", "edits"):
        log("%s: %s" % (k, dict(Counter(v for _, v in results[k]))))
    log("problems: %d" % len(results["problems"]))
    for where, what in results["problems"]:
        log("  PROBLEM %s: %s" % (where, what))
    log("=== cn step5 apply end ===")
    return 0 if not results["problems"] else 2


if __name__ == "__main__":
    sys.exit(main())
