#!/usr/bin/env python3
# SPDX-License-Identifier: CC0-1.0

"""Re-chain banner pages so prev and next stay within one track.

Banner runs chain on four tracks: Trekker exclusive, Trekker rerun,
Disc exclusive, and Disc rerun. A series with three or more runs
chains within itself instead. A rerun is any second or later run of
a series, in start order. Hand-made pages often chain every run of a
kind into one sequence, which puts reruns in the exclusive chain;
this script plans the corrected prev, next, and alongside values
for every limited banner page.

The alongside value is only the opposite-kind run that shares the
identical start and end window. A run whose current alongside link
names a single opposite-kind run that links back, but whose window
differs, is reported and left unchanged, because the window values
themselves may carry the error. A series whose runs disagree on
their first featured item is reported and left unchanged; series
that chain within themselves are exempt, because their featured
item rotates by design.

Dry run by default; pass --apply to write. Apply mode writes
through the publisher and needs the banner_track_rechain summary
in edit-summaries.yaml; it stops if that summary is missing.
Series pages and permanent banners are not touched.
"""

import argparse
import datetime
import sys

from core import wikitext
from core.contracts import PageEditItem
from core.publisher import Publisher, SummaryError
from core.wiki import load_summaries
from pipelines.news import baseline
from pipelines.news.generate import (
    _assign_tracks,
    _baseline_runs,
    _neighbors,
)

SUMMARY_KEY = "banner_track_rechain"
FIELDS = ("prev", "next", "alongside")


def _featured_first(text):
    """First featured item of a page, from its BannerDrops call."""
    node = wikitext.find_template(text, "BannerDrops")
    if node is None:
        return None
    for param in node.params:
        if not param.showkey:
            return str(param.value).strip()
    return None


def _parseable(value):
    """Whether a BannerData date value parses as an ISO timestamp."""
    if not value:
        return False
    try:
        datetime.datetime.fromisoformat(value)
    except ValueError:
        return False
    return True


def _track_label(run):
    """Short human-readable name of one run's track."""
    track = run["track"]
    if track[0] == "series":
        return f"series:{track[1]}"
    return f"{track[0]}-{track[1]}"


def _link(value):
    """Render one title as a wikilink, or a blank marker."""
    return f"[[{value}]]" if value else "(blank)"


def _links(values):
    """Render a list of titles as wikilinks, or a blank marker."""
    if not values:
        return "(blank)"
    return "<br>".join(f"[[{value}]]" for value in values)


def build_runs(texts):
    """(eligible runs, report lines) from the baseline page texts.

    Eligible runs carry a track, prev_title, and next_title, set by
    the shared track logic in pipelines.news.generate. Runs with an
    unparseable start, and every run of a series whose runs disagree
    on their first featured item, are reported and excluded.
    """
    parsed = baseline.parse_baseline(texts)
    runs = _baseline_runs(parsed)
    reports = []
    for run in runs:
        run["featured"] = _featured_first(texts.get(run["title"]) or "")
        if not _parseable(run["start_iso"]):
            reports.append(
                f"{run['title']}: start {run['start_iso']!r} is missing "
                "or unparseable; run excluded"
            )
            run["excluded"] = True
        if run["end_iso"] and not _parseable(run["end_iso"]):
            reports.append(
                f"{run['title']}: end {run['end_iso']!r} is unparseable; "
                "alongside matching may fail"
            )
    by_series = {}
    for run in runs:
        by_series.setdefault(run["name"], []).append(run)
    for name, group in sorted(by_series.items()):
        if len(group) >= 3:
            continue
        featured = {run["featured"] for run in group}
        if len(featured) > 1:
            reports.append(
                f"{name}: runs disagree on the first featured item "
                f"({', '.join(sorted(str(item) for item in featured))}); "
                "series excluded"
            )
            for run in group:
                run["excluded"] = True
    eligible = [run for run in runs if not run.get("excluded")]
    _assign_tracks(eligible)
    _neighbors(eligible)
    return eligible, reports


def expected_alongside(run, runs):
    """(titles, report) for one run's alongside value.

    titles is None when the value must be left unchanged: more than
    one opposite-kind run shares the window, or the current mutual
    alongside partner's window differs from this run's window.
    """
    partners = [
        other
        for other in runs
        if other is not run
        and other["kind"] != run["kind"]
        and run["start_iso"]
        and other["start_iso"] == run["start_iso"]
        and other["end_iso"] == run["end_iso"]
        and other["end_iso"]
    ]
    if len(partners) == 1:
        return [partners[0]["title"]], None
    if len(partners) > 1:
        names = ", ".join(sorted(partner["title"] for partner in partners))
        return None, (
            f"{run['title']}: {len(partners)} opposite-kind runs share "
            f"its window ({names}); alongside left unchanged"
        )
    current = run["alongside"]
    if len(current) == 1:
        by_title = {other["title"]: other for other in runs}
        partner = by_title.get(current[0])
        if (
            partner is not None
            and partner["kind"] != run["kind"]
            and run["title"] in partner["alongside"]
        ):
            return None, (
                f"{run['title']}: alongside partner {partner['title']} "
                "has a different window; alongside left unchanged"
            )
    return [], None


def plan_runs(runs):
    """(changes, reports) for every eligible run.

    Each change maps a title to its new prev, next, and alongside
    title lists, plus the rendered replacement page text.
    """
    changes = {}
    reports = []
    for run in sorted(runs, key=lambda r: (r["start_iso"], r["title"])):
        alongside, report = expected_alongside(run, runs)
        if report:
            reports.append(report)
        new_values = {
            "prev": [run["prev_title"]] if run["prev_title"] else [],
            "next": [run["next_title"]] if run["next_title"] else [],
            "alongside": (
                run["alongside"] if alongside is None else alongside
            ),
        }
        old_values = {
            "prev": [run["prev"]] if run["prev"] else [],
            "next": [run["next"]] if run["next"] else [],
            "alongside": run["alongside"],
        }
        if new_values == old_values:
            continue
        changes[run["title"]] = (run, old_values, new_values)
    return changes, reports


def apply_values(text, new_values):
    """Page text with the planned BannerData values set, or None."""
    for field in FIELDS:
        value = _links(new_values[field])
        if value == "(blank)":
            value = ""
        updated = wikitext.set_template_param(
            text, "BannerData", field, value
        )
        if updated is None:
            return None
        text = updated
    return text


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--apply",
        action="store_true",
        help="write changes to the wiki (default is a dry run)",
    )
    args = parser.parse_args()

    summaries = {}
    if args.apply:
        summaries = load_summaries()
        if SUMMARY_KEY not in summaries:
            print(
                f"STOP: summary {SUMMARY_KEY!r} missing from "
                "edit-summaries.yaml"
            )
            return 1

    try:
        texts = baseline.load_baseline_texts()
    except RuntimeError as e:
        print(f"error: {e}")
        return 1

    runs, reports = build_runs(texts)
    changes, plan_reports = plan_runs(runs)
    reports += plan_reports
    by_title = {run["title"]: run for run in runs}

    items = []
    for title in sorted(
        changes, key=lambda t: (by_title[t]["start_iso"], t)
    ):
        run, old_values, new_values = changes[title]
        parts = []
        for field in FIELDS:
            if old_values[field] != new_values[field]:
                parts.append(
                    f"{field}: {_links(old_values[field])} -> "
                    f"{_links(new_values[field])}"
                )
        print(f"PLAN {title} [{_track_label(run)}]: " + "; ".join(parts))
        new_text = apply_values(texts[title], new_values)
        if new_text is None:
            reports.append(f"{title}: a parameter could not be rewritten")
            continue
        items.append(
            PageEditItem(
                title=title,
                text=new_text,
                base_text=texts[title],
                summary_key=SUMMARY_KEY,
                tag=f"rechain {title}",
            )
        )
    for run in sorted(runs, key=lambda r: (r["start_iso"], r["title"])):
        if run["title"] not in changes:
            print(f"OK {run['title']} [{_track_label(run)}]: no change")
    for report in reports:
        print(f"REPORT {report}")

    if args.apply and items:
        try:
            publisher = Publisher(
                summaries,
                (SUMMARY_KEY,),
                file_exists=baseline.file_exists,
                apply_link_edit=baseline.apply_link_edit,
            )
        except SummaryError as e:
            print(f"STOP: {e}")
            return 1
        results = publisher.apply_page_edits(items)
        print(f"apply: {sum(results)} of {len(items)} page(s) edited")

    mode = "apply" if args.apply else "dry run"
    print(
        f"{mode}: {len(changes)} page(s) to change, "
        f"{len(reports)} report(s), {len(runs)} run(s) checked"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
