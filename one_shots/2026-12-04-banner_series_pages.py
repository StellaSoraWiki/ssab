#!/usr/bin/env python3
"""Create banner series pages that are missing on the wiki.

Every banner page names a series in its {{BannerData}} block, and each
series has a series page built from {{BannerSeriesTop}} and
{{BannerSeriesHistory}}. This script enumerates the series named by
banner pages, finds the ones with no series page, and plans a page for
each in the exact format of the existing series pages.

The feature parameter is the featured item shared by every run of the
series: the first {{BannerDrops}} item on each banner page, cross-checked
against the featured list stored for the banner in data/ssab.db. A
series whose runs disagree on the featured item, whose runs carry more
than one banner type, or whose featured item cannot be confirmed from
the database is reported instead of guessed. Existing pages are never
overwritten.

Dry run by default; pass --apply to write. Apply mode needs the
banner_series_create summary in edit-summaries.yaml and stops if it
is missing. After writing, each new page is parsed back and its
History table is checked for the series' runs.
"""

import argparse
import json
import re
import sqlite3
import sys
import time

from shared.config import load_flags
from shared.storage import DATA
from shared.wiki import api_get, load_summaries, login_wiki, wiki_client

_COMMON = load_flags("common")
SUMMARY_KEY = "banner_series_create"


def embeddedin_titles(template):
    """Titles of mainspace pages that transclude the named template."""
    titles = []
    cont = {}
    while True:
        d = api_get(
            {
                "action": "query",
                "list": "embeddedin",
                "eititle": template,
                "einamespace": "0",
                "eilimit": str(_COMMON["wiki_list_limit"]),
                **cont,
            }
        )
        titles += [m["title"] for m in d["query"]["embeddedin"]]
        if "continue" not in d:
            break
        cont = d["continue"]
    return titles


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


def split_top_level(inner):
    """Split a template body on top-level pipes."""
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
    return parts


def parse_params(inner):
    """Split a template body into {key: value} on top-level pipes."""
    params = {}
    for part in split_top_level(inner):
        key, sep, value = part.partition("=")
        if sep:
            params[key.strip().lower()] = value.strip()
    return params


def first_drop(text):
    """First featured item of a banner page's {{BannerDrops}} block."""
    span = template_span(text, "BannerDrops")
    if span is None:
        return None
    for part in split_top_level(span[2]):
        item = part.strip()
        if item and not item.lower().startswith("type"):
            return item
    return None


def stored_features():
    """Map each banner name in ssab.db to its stored featured items."""
    db = sqlite3.connect(DATA / "ssab.db")
    try:
        rows = db.execute("SELECT name, featured FROM banners").fetchall()
    finally:
        db.close()
    out = {}
    for name, featured in rows:
        try:
            items = json.loads(featured)
        except ValueError:
            continue
        if items:
            out.setdefault(name, set()).add(items[0])
    return out


def series_page_text(banner_type, feature):
    """Series page wikitext in the format of the existing series pages."""
    lines = ["{{BannerSeriesTop", f"|type = {banner_type}"]
    if feature:
        lines.append(f"|feature = {feature}")
    lines += [
        "}}",
        "",
        "== History ==",
        "",
        "{{BannerSeriesHistory",
        f"|type = {banner_type}",
        "}}",
    ]
    return "\n".join(lines)


def plan(banner_texts, series_pages, stored):
    """(creations, reports) for every series named by a banner page.

    creations maps a series name to (page text, run titles). reports is
    a list of (series, reason) for series that cannot be planned safely.
    """
    runs = {}
    for title in sorted(banner_texts):
        text = banner_texts[title]
        if text is None:
            continue
        span = template_span(text, "BannerData")
        if span is None:
            continue
        data = parse_params(span[2])
        series = data.get("series", "")
        if not series:
            continue
        runs.setdefault(series, []).append(
            (title, data.get("type", ""), first_drop(text))
        )

    creations = {}
    reports = []
    for series in sorted(runs):
        if series in series_pages:
            continue
        group = runs[series]
        types = {t for _, t, _ in group}
        if len(types) != 1:
            reports.append(
                (series, f"runs carry more than one type: {sorted(types)}")
            )
            continue
        firsts = {f for _, _, f in group}
        if len(firsts) != 1 or None in firsts:
            reports.append(
                (series, f"runs disagree on the featured item: {sorted(firsts)}")
            )
            continue
        feature = group[0][2]
        db_firsts = stored.get(series)
        if not db_firsts:
            reports.append((series, "no featured item stored in ssab.db"))
            continue
        if db_firsts != {feature}:
            reports.append(
                (
                    series,
                    f"stored featured item {sorted(db_firsts)} disagrees "
                    f"with the banner pages ({feature})",
                )
            )
            continue
        creations[series] = (
            series_page_text(group[0][1], feature),
            [t for t, _, _ in group],
        )
    return creations, reports


def history_renders(title, run_titles):
    """True when the parsed series page links every run in its History."""
    for attempt in range(3):
        d = api_get(
            {
                "action": "parse",
                "page": title,
                "prop": "text",
                "disableeditsection": "1",
            }
        )
        html = d["parse"]["text"]
        if all(t in html for t in run_titles):
            return True
        if attempt < 2:
            time.sleep(_COMMON["retry_pause_seconds"])
    return False


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--apply",
        action="store_true",
        help="write changes to the wiki (default is a dry run)",
    )
    args = parser.parse_args()

    try:
        banner_titles = embeddedin_titles("Template:BannerData")
        series_pages = set(embeddedin_titles("Template:BannerSeriesTop"))
        banner_texts = fetch_texts(banner_titles)
    except RuntimeError as e:
        print(f"error: {e}")
        return 1

    creations, reports = plan(banner_texts, series_pages, stored_features())

    # A series title may exist as a page without the series template;
    # never overwrite a page that is already there
    candidates = fetch_texts(sorted(creations))
    for series in sorted(creations):
        if candidates.get(series) is not None:
            reports.append(
                (series, "page exists without BannerSeriesTop; not overwritten")
            )
            del creations[series]

    summaries = {}
    site = None
    if args.apply:
        summaries = load_summaries()
        if SUMMARY_KEY not in summaries:
            print(f"STOP: summary {SUMMARY_KEY!r} missing from edit-summaries.yaml")
            return 1
        site = wiki_client().Site()
        login_wiki(site)

    for series, reason in reports:
        print(f"REPORT {series}: {reason}")

    created = 0
    for series in sorted(creations):
        text, run_titles = creations[series]
        if not args.apply:
            print(f"CREATE {series}:")
            for line in text.splitlines():
                print("  " + line)
            continue
        page = wiki_client().Page(site, series)
        if page.exists():
            print(f"SKIP {series}: page already exists")
            continue
        page.text = text
        page.save(summary=summaries[SUMMARY_KEY])
        created += 1
        print(f"CREATED {series}")
        if history_renders(series, run_titles):
            print(f"VERIFIED {series}: History lists {len(run_titles)} run(s)")
        else:
            print(f"REPORT {series}: History does not list its runs yet")

    mode = "apply" if args.apply else "dry run"
    done = created if args.apply else len(creations)
    print(f"{mode}: {done} series page(s) to create, {len(reports)} report(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
