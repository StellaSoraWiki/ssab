#!/usr/bin/env python3
# SPDX-License-Identifier: CC0-1.0

"""Rewrite bare BannerData dates as ISO-8601 timestamps with a timezone.

Banner pages carry full timestamps in their {{Countdown}} call, but
hand-made pages often leave the {{BannerData}} start and end parameters
as bare dates (YYYY-MM-DD). For each such parameter, this script takes
the time from the matching Countdown parameter (start-time or
end-time) and writes YYYY-MM-DDTHH:MM-07:00. Pages that already carry
a time are skipped, and pages whose Countdown time is missing or
disagrees on the date are reported instead of guessed.

Dry run by default; pass --apply to write. Apply mode needs the
banner_add_timezone summary in edit-summaries.yaml and stops if it
is missing.
"""

import argparse
import difflib
import re
import sys

from core.config import load_flags
from core.wiki import api_get, load_summaries, login_wiki, wiki_client

_COMMON = load_flags("core/common")
SUMMARY_KEY = "banner_add_timezone"
BARE_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
COUNTDOWN_RE = re.compile(
    r"^(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2})"
    r"(?::\d{2}(?:\.\d+)?)?\s*(Z|[+-]\d{2}:?\d{2})?$"
)
OFFSET = "-07:00"
FIELDS = (("start", "start-time"), ("end", "end-time"))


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


def iso_from_countdown(value, bare_date):
    """Build the ISO-8601 value for a bare date from a Countdown value.

    Returns None when the Countdown value does not parse or its date
    part disagrees with the bare date.
    """
    m = COUNTDOWN_RE.match(value.strip())
    if not m or m.group(1) != bare_date:
        return None
    return f"{bare_date}T{m.group(2)}{OFFSET}"


def plan_page(text):
    """(new_text, notes) for one page; new_text is None if unchanged."""
    span = template_span(text, "BannerData")
    if span is None:
        return (None, ["no BannerData block"])
    data = parse_params(span[2])
    bare = {
        field: data[field]
        for field, _ in FIELDS
        if data.get(field) and BARE_DATE_RE.match(data[field])
    }
    if not bare:
        return (None, [])
    cd_span = template_span(text, "Countdown")
    countdown = parse_params(cd_span[2]) if cd_span else {}
    new_text = text
    notes = []
    changed = False
    for field, cd_key in FIELDS:
        if field not in bare:
            continue
        raw = countdown.get(cd_key)
        if not raw:
            notes.append(f"{field}: no Countdown {cd_key} to take a time from")
            continue
        iso = iso_from_countdown(raw, bare[field])
        if iso is None:
            notes.append(
                f"{field}: Countdown {cd_key} {raw!r} does not match "
                f"the bare date {bare[field]}"
            )
            continue
        updated = set_param(new_text, "BannerData", field, iso)
        if updated is None:
            notes.append(f"{field}: parameter could not be rewritten")
            continue
        new_text = updated
        changed = True
    return (new_text if changed else None, notes)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--apply",
        action="store_true",
        help="write changes to the wiki (default is a dry run)",
    )
    args = parser.parse_args()

    try:
        titles = banner_pages()
        texts = fetch_texts(titles)
    except RuntimeError as e:
        print(f"error: {e}")
        return 1

    summaries = {}
    if args.apply:
        summaries = load_summaries()
        if SUMMARY_KEY not in summaries:
            print(f"STOP: summary {SUMMARY_KEY!r} missing from edit-summaries.yaml")
            return 1
        site = wiki_client().Site()
        login_wiki(site)

    planned = 0
    reports = 0
    for title in titles:
        text = texts.get(title)
        if text is None:
            print(f"REPORT {title}: page text could not be read")
            reports += 1
            continue
        new_text, notes = plan_page(text)
        for note in notes:
            print(f"REPORT {title}: {note}")
            reports += 1
        if new_text is None:
            continue
        planned += 1
        if not args.apply:
            print(f"DIFF {title}:")
            diff = difflib.unified_diff(
                text.splitlines(),
                new_text.splitlines(),
                fromfile=title,
                tofile=title + " (fixed)",
                lineterm="",
            )
            for line in diff:
                print("  " + line)
            continue
        page = wiki_client().Page(site, title)
        again, _ = plan_page(page.text)
        if again is None:
            print(f"SKIP {title}: no longer needs the fix")
            planned -= 1
            continue
        page.text = again
        page.save(summary=summaries[SUMMARY_KEY])
        print(f"EDITED {title}")

    mode = "apply" if args.apply else "dry run"
    print(f"{mode}: {planned} page(s) to fix, {reports} report(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
