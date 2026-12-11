#!/usr/bin/env python3
# SPDX-License-Identifier: CC0-1.0

"""Move banner images to the name format that includes the language code.

Banner pages set their image through {{BannerData}} with a name such as
"Banner <series> <YYYY-MM-DD>.png". The target format inserts the
language code before the extension: "Banner <series> <YYYY-MM-DD>
EN.png". For each banner page whose image lacks the code, this script
plans a file move to the target name and an edit that points the page's
image parameter at it.

Dry run by default; pass --apply to write. Apply mode needs the
banner_file_move_en and banner_page_image_en summaries in
edit-summaries.yaml and stops if either is missing.
"""

import argparse
import re
import sys

from core.config import load_flags
from core.wiki import api_get, load_summaries, login_wiki, wiki_client

_COMMON = load_flags("core/common")
MOVE_SUMMARY_KEY = "banner_file_move_en"
EDIT_SUMMARY_KEY = "banner_page_image_en"
OTHER_LANG_RE = re.compile(r" (JP|KR|CN)(\.[^.]+)$")
EN_RE = re.compile(r" EN\.[^.]+$")


def banner_pages():
    """Titles of pages that transclude BannerData or sit in its category."""
    titles = set()
    cont = {}
    while True:
        d = api_get(
            {
                "action": "query",
                "list": "embeddedin",
                "eititle": "Template:BannerData",
                "einamespace": "0",
                "eilimit": str(_COMMON["wiki_list_limit"]),
                **cont,
            }
        )
        titles.update(m["title"] for m in d["query"]["embeddedin"])
        if "continue" not in d:
            break
        cont = d["continue"]
    cont = {}
    while True:
        d = api_get(
            {
                "action": "query",
                "list": "categorymembers",
                "cmtitle": "Category:Banners",
                "cmtype": "page",
                "cmnamespace": "0",
                "cmlimit": str(_COMMON["wiki_list_limit"]),
                **cont,
            }
        )
        titles.update(m["title"] for m in d["query"]["categorymembers"])
        if "continue" not in d:
            break
        cont = d["continue"]
    return sorted(titles)


def fetch_texts(titles):
    """Map each title to its wikitext, or None if the page is missing."""
    out = {}
    size = _COMMON["wiki_batch_size"]
    for i in range(0, len(titles), size):
        batch = titles[i : i + size]
        d = api_get(
            {
                "action": "query",
                "titles": "|".join(batch),
                "prop": "revisions",
                "rvprop": "content",
                "rvslots": "main",
            }
        )
        for page in d["query"]["pages"]:
            if "revisions" not in page:
                out[page["title"]] = None
            else:
                out[page["title"]] = page["revisions"][0]["slots"]["main"][
                    "content"
                ]
    return out


def template_span(text, name):
    """(start, end, inner) of the first {{name ...}} block, or None.

    The end index is just past the closing braces and the inner text
    excludes the opening braces and the template name.
    """
    m = re.search(r"\{\{\s*" + re.escape(name) + r"\b", text)
    if not m:
        return None
    depth = 0
    i = m.start()
    while i < len(text):
        pair = text[i : i + 2]
        if pair == "{{":
            depth += 1
            i += 2
        elif pair == "}}":
            depth -= 1
            i += 2
            if depth == 0:
                return (m.start(), i, text[m.end() : i - 2])
        else:
            i += 1
    return None


def parse_params(inner):
    """Split a template body into {key: value} on top-level pipes."""
    parts = []
    depth = 0
    link = 0
    buf = []
    i = 0
    while i < len(inner):
        pair = inner[i : i + 2]
        if pair == "{{":
            depth += 1
            buf.append(pair)
            i += 2
        elif pair == "}}":
            depth -= 1
            buf.append(pair)
            i += 2
        elif pair == "[[":
            link += 1
            buf.append(pair)
            i += 2
        elif pair == "]]":
            link -= 1
            buf.append(pair)
            i += 2
        elif inner[i] == "|" and depth == 0 and link == 0:
            parts.append("".join(buf))
            buf = []
            i += 1
        else:
            buf.append(inner[i])
            i += 1
    parts.append("".join(buf))
    params = {}
    for part in parts:
        key, sep, value = part.partition("=")
        if sep:
            params[key.strip().lower()] = value.strip()
    return params


def set_param(text, name, key, new_value):
    """Return text with one parameter of the named template replaced."""
    span = template_span(text, name)
    if span is None:
        return None
    start, end, inner = span
    m = re.search(r"\|\s*" + re.escape(key) + r"\s*=\s*", inner)
    if not m:
        return None
    value_start = m.end()
    value_end = inner.find("|", value_start)
    if value_end == -1:
        value_end = len(inner)
    while value_end > value_start and inner[value_end - 1] in " \t\r\n":
        value_end -= 1
    new_inner = inner[:value_start] + new_value + inner[value_end:]
    return text[: start + 2] + name + new_inner + text[end - 2 :]


def en_name(image):
    """Classify an image name against the target format.

    Returns (status, target): status is "ok" (already in format),
    "move" (target holds the new name), or "report" (target holds the
    reason the name needs a manual decision).
    """
    if EN_RE.search(image):
        return ("ok", None)
    m = OTHER_LANG_RE.search(image)
    if m:
        return ("report", f"name carries the {m.group(1)} language code")
    if "." not in image:
        return ("report", "name has no extension")
    stem, ext = image.rsplit(".", 1)
    return ("move", f"{stem} EN.{ext}")


def file_exists(name):
    d = api_get({"action": "query", "titles": "File:" + name})
    return "missing" not in d["query"]["pages"][0]


def build_plan():
    """(moves, reports): planned moves keyed by source file, plus notes."""
    titles = banner_pages()
    texts = fetch_texts(titles)
    moves = {}
    reports = []
    for title in titles:
        text = texts.get(title)
        if text is None:
            reports.append((title, "page text could not be read"))
            continue
        span = template_span(text, "BannerData")
        if span is None:
            reports.append((title, "no BannerData block"))
            continue
        image = parse_params(span[2]).get("image", "")
        if not image:
            reports.append((title, "BannerData has no image parameter"))
            continue
        status, target = en_name(image)
        if status == "ok":
            continue
        if status == "report":
            reports.append((title, f"image {image!r}: {target}"))
            continue
        entry = moves.setdefault(image, {"to": target, "pages": []})
        entry["pages"].append(title)
    return moves, reports


def check_move(image, target):
    """None if the move can proceed, else the reason it cannot."""
    if not file_exists(image):
        return "source file does not exist"
    if file_exists(target):
        return "target file already exists"
    return None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--apply",
        action="store_true",
        help="write changes to the wiki (default is a dry run)",
    )
    args = parser.parse_args()

    try:
        moves, reports = build_plan()
    except RuntimeError as e:
        print(f"error: {e}")
        return 1

    summaries = {}
    if args.apply:
        summaries = load_summaries()
        missing = [
            k for k in (MOVE_SUMMARY_KEY, EDIT_SUMMARY_KEY) if k not in summaries
        ]
        if missing:
            print(f"STOP: summaries missing from edit-summaries.yaml: {missing}")
            return 1

    site = None
    if args.apply:
        site = wiki_client().Site()
        login_wiki(site)

    planned = 0
    for image in sorted(moves):
        entry = moves[image]
        target = entry["to"]
        problem = check_move(image, target)
        if problem:
            for title in entry["pages"]:
                reports.append((title, f"image {image!r}: {problem}"))
            continue
        planned += 1
        if not args.apply:
            print(f"MOVE File:{image} -> File:{target}")
            for title in entry["pages"]:
                print(f"EDIT {title}: image = {image} -> {target}")
            continue
        src = wiki_client().FilePage(site, "File:" + image)
        src.move(
            "File:" + target,
            reason=summaries[MOVE_SUMMARY_KEY],
            noredirect=False,
        )
        print(f"MOVED File:{image} -> File:{target}")
        for title in entry["pages"]:
            page = wiki_client().Page(site, title)
            new_text = set_param(page.text, "BannerData", "image", target)
            if new_text is None or new_text == page.text:
                reports.append((title, "image parameter could not be updated"))
                continue
            page.text = new_text
            page.save(summary=summaries[EDIT_SUMMARY_KEY])
            print(f"EDITED {title}: image = {target}")

    for title, note in sorted(reports):
        print(f"REPORT {title}: {note}")
    mode = "apply" if args.apply else "dry run"
    print(f"{mode}: {planned} move(s) planned, {len(reports)} report(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
