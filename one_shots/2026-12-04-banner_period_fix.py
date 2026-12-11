#!/usr/bin/env python3
# SPDX-License-Identifier: CC0-1.0

"""Correct the period values on four banner pages.

Two pairs of banner pages carry period values that disagree with
their own Countdown calls and with the extracted banner records in
the pipeline database, so the pair in each case does not share one
window:

* Afternoon Glimmer into the Green/2026-08-03 has a malformed
  BannerData end with the time separator missing. Its Countdown
  end and the stored record both carry the correct end.
* A Breezy Romance/2026-08-02, its alongside partner, ends twelve
  hours early in its BannerData and Countdown, and the start Time
  call on the same page carries a time parameter that disagrees
  with its own text and Countdown. The stored record and the
  partner page's Countdown carry the correct end.
* Bathed in Warm Smiles, We Linger/2026-09-28 and Innocent Dream
  Untouched/2026-09-28 start an hour apart in the afternoon, but
  the announcement resolves to the end of that day's maintenance,
  and the stored record for both runs carries that same later
  start. Both pages move to the stored start.

Every corrected value is derived from the page's own Countdown or
from the stored banner record, and the two sources must agree. A
page whose current values differ from the values this script
expects to find is reported and left unchanged.

Dry run by default; pass --apply to write. Apply mode writes
through the publisher and needs the banner_correct_dates summary
in edit-summaries.yaml; it stops if that summary is missing.
"""

import argparse
import difflib
import sys

from core import wikitext
from core.contracts import PageEditItem
from core.publisher import Publisher, SummaryError
from core.wiki import load_summaries
from pipelines.news import baseline, store

SUMMARY_KEY = "banner_correct_dates"

_AFTERNOON = "Afternoon Glimmer into the Green/2026-08-03"
_BREEZY = "A Breezy Romance/2026-08-02"
_BATHED = "Bathed in Warm Smiles, We Linger/2026-09-28"
_INNOCENT = "Innocent Dream Untouched/2026-09-28"
_TITLES = (_AFTERNOON, _BREEZY, _BATHED, _INNOCENT)

# The current values each fix expects to find. A page that no
# longer carries them is reported instead of edited
_EXPECTED = {
    _AFTERNOON: {"data_end": "2026-08-2419:59-07:00"},
    _BREEZY: {
        "data_end": "2026-08-24T12:59-07:00",
        "start_time_param": "14:00",
    },
    _BATHED: {"data_start": "2026-09-28T14:00-07:00"},
    _INNOCENT: {"data_start": "2026-09-28T15:00-07:00"},
}


def _split_iso(iso):
    """(date, clock) of an ISO timestamp, split at the T."""
    date, _, rest = iso.partition("T")
    return date, rest[:5]


def _time_text(iso):
    """Display text of a Time call for one ISO timestamp."""
    date, clock = _split_iso(iso)
    return f"{date} {clock} UTC\u20137"


def _templates(text, name):
    """Every template node with the given name, in page order."""
    return [
        node
        for node in wikitext.parse(text).filter_templates()
        if str(node.name).strip().casefold() == name.casefold()
    ]


def _named_param(node, key):
    for param in node.params:
        if param.showkey and str(param.name).strip() == key:
            return param
    return None


def _set_param_value(param, new_value):
    """Set one parameter's value, keeping its outer whitespace."""
    old = str(param.value)
    lead = old[: len(old) - len(old.lstrip())]
    trail = old[len(old.rstrip()) :]
    param.value = lead + new_value + trail


def _set_nth_param(text, name, index, key, new_value):
    """Text with one parameter of the index-th named template set.

    key None sets the template's first positional parameter.
    Returns None when the template or parameter is absent.
    """
    code = wikitext.parse(text)
    nodes = [
        node
        for node in code.filter_templates()
        if str(node.name).strip().casefold() == name.casefold()
    ]
    if index >= len(nodes):
        return None
    node = nodes[index]
    if key is None:
        target = next((p for p in node.params if not p.showkey), None)
    else:
        target = _named_param(node, key)
    if target is None:
        return None
    _set_param_value(target, new_value)
    return str(code)


def _time_index(text, date):
    """Index of the Time call whose date parameter is the date."""
    for index, node in enumerate(_templates(text, "Time")):
        param = _named_param(node, "date")
        if param is not None and str(param.value).strip() == date:
            return index
    return None


def _set_time_call(text, date, new_iso, changes, label):
    """Text with the Time call for one date moved to a new timestamp."""
    index = _time_index(text, date)
    if index is None:
        return None
    new_date, new_clock = _split_iso(new_iso)
    for key, value in (
        (None, _time_text(new_iso)),
        ("date", new_date),
        ("time", new_clock),
    ):
        updated = _set_nth_param(text, "Time", index, key, value)
        if updated is None:
            return None
        text = updated
    changes.append(f"{label}: -> {_time_text(new_iso)}")
    return text


def _record(banners, name, start_iso=None, end_iso=None):
    """The one stored banner record matching the given window ends."""
    matches = [
        banner
        for banner in banners
        if banner["name"] == name
        and (start_iso is None or banner["start_iso"] == start_iso)
        and (end_iso is None or banner["end_iso"] == end_iso)
    ]
    return matches[0] if len(matches) == 1 else None


def _check_current(title, text, reports):
    """Whether a page still carries the values its fix expects."""
    data = wikitext.template_params(text, "BannerData") or {}
    expected = _EXPECTED[title]
    ok = True
    for field, key in (("end", "data_end"), ("start", "data_start")):
        if key in expected and data.get(field) != expected[key]:
            reports.append(
                f"{title}: BannerData {field} is {data.get(field)!r}, "
                f"expected {expected[key]!r}; page left unchanged"
            )
            ok = False
    return ok


def _plan_afternoon(text, banners, reports):
    """(new text, changes) fixing the malformed BannerData end."""
    title = _AFTERNOON
    data = wikitext.template_params(text, "BannerData")
    countdown = wikitext.template_params(text, "Countdown") or {}
    derived_end = countdown.get("end-time", "")
    record = _record(banners, data["series"], start_iso=data.get("start"))
    if record is None or record["end_iso"] != derived_end:
        reports.append(
            f"{title}: Countdown end {derived_end!r} and the stored "
            "record do not agree; page left unchanged"
        )
        return None, []
    updated = wikitext.set_template_param(
        text, "BannerData", "end", derived_end
    )
    if updated is None:
        reports.append(f"{title}: BannerData end could not be rewritten")
        return None, []
    return updated, [f"BannerData end: {data['end']} -> {derived_end}"]


def _plan_breezy(text, partner_text, banners, reports):
    """(new text, changes) fixing the end and the start Time call."""
    title = _BREEZY
    data = wikitext.template_params(text, "BannerData")
    countdown = wikitext.template_params(text, "Countdown") or {}
    partner_countdown = (
        wikitext.template_params(partner_text, "Countdown") or {}
    )
    record = _record(
        banners, data["series"], start_iso=countdown.get("start-time")
    )
    derived_end = record["end_iso"] if record else ""
    if (
        not derived_end
        or partner_countdown.get("end-time") != derived_end
        or countdown.get("end-time") != data.get("end")
    ):
        reports.append(
            f"{title}: stored end {derived_end!r}, partner Countdown "
            f"end {partner_countdown.get('end-time')!r}, and this "
            "page's BannerData and Countdown ends do not agree; "
            "page left unchanged"
        )
        return None, []
    start_clock = _split_iso(countdown["start-time"])[1]
    time_nodes = _templates(text, "Time")
    start_index = _time_index(text, _split_iso(data["start"])[0])
    start_param = (
        _named_param(time_nodes[start_index], "time")
        if start_index is not None and start_index < len(time_nodes)
        else None
    )
    if (
        start_param is None
        or str(start_param.value).strip()
        != _EXPECTED[title]["start_time_param"]
    ):
        reports.append(
            f"{title}: start Time parameter is not "
            f"{_EXPECTED[title]['start_time_param']!r}; page left unchanged"
        )
        return None, []
    changes = []
    updated = wikitext.set_template_param(
        text, "BannerData", "end", derived_end
    )
    if updated is not None:
        changes.append(f"BannerData end: {data['end']} -> {derived_end}")
        updated = wikitext.set_template_param(
            updated, "Countdown", "end-time", derived_end
        )
    if updated is not None:
        changes.append(
            f"Countdown end-time: {countdown['end-time']} -> {derived_end}"
        )
        updated = _set_time_call(
            updated,
            _split_iso(data["end"])[0],
            derived_end,
            changes,
            "Time end",
        )
    if updated is not None:
        fixed = _set_nth_param(
            updated, "Time", start_index, "time", start_clock
        )
        if fixed is not None:
            changes.append(
                f"Time start time=: "
                f"{_EXPECTED[title]['start_time_param']} -> {start_clock}"
            )
            updated = fixed
    if updated is None:
        reports.append(f"{title}: a parameter could not be rewritten")
        return None, []
    return updated, changes


def _plan_pair_start(title, text, banners, derived_start, reports):
    """(new text, changes) moving one pair page's start."""
    data = wikitext.template_params(text, "BannerData")
    countdown = wikitext.template_params(text, "Countdown") or {}
    if countdown.get("start-time") != data.get("start"):
        reports.append(
            f"{title}: BannerData start {data.get('start')!r} and "
            f"Countdown start {countdown.get('start-time')!r} differ; "
            "page left unchanged"
        )
        return None, []
    changes = []
    updated = wikitext.set_template_param(
        text, "BannerData", "start", derived_start
    )
    if updated is not None:
        changes.append(
            f"BannerData start: {data['start']} -> {derived_start}"
        )
        updated = wikitext.set_template_param(
            updated, "Countdown", "start-time", derived_start
        )
    if updated is not None:
        changes.append(
            f"Countdown start-time: {countdown['start-time']} "
            f"-> {derived_start}"
        )
        updated = _set_time_call(
            updated,
            _split_iso(data["start"])[0],
            derived_start,
            changes,
            "Time start",
        )
    if updated is None:
        reports.append(f"{title}: a parameter could not be rewritten")
        return None, []
    return updated, changes


def build_plan(texts, banners):
    """(new texts by title, changes by title, report lines)."""
    new_texts = {}
    changes = {}
    reports = []
    usable = {}
    for title in _TITLES:
        text = texts.get(title)
        if text is None:
            reports.append(f"{title}: page text could not be read")
        elif _check_current(title, text, reports):
            usable[title] = text

    if _AFTERNOON in usable:
        updated, found = _plan_afternoon(usable[_AFTERNOON], banners, reports)
        if updated is not None:
            new_texts[_AFTERNOON] = updated
            changes[_AFTERNOON] = found
    if _BREEZY in usable and _AFTERNOON in texts and texts[_AFTERNOON]:
        updated, found = _plan_breezy(
            usable[_BREEZY], texts[_AFTERNOON], banners, reports
        )
        if updated is not None:
            new_texts[_BREEZY] = updated
            changes[_BREEZY] = found

    pair_records = {}
    for title in (_BATHED, _INNOCENT):
        if title not in usable:
            continue
        data = wikitext.template_params(usable[title], "BannerData")
        record = _record(banners, data["series"], end_iso=data.get("end"))
        if record is None:
            reports.append(
                f"{title}: no unique stored record matches its end; "
                "page left unchanged"
            )
        else:
            pair_records[title] = record["start_iso"]
    pair_starts = set(pair_records.values())
    if len(pair_starts) == 1:
        derived_start = pair_starts.pop()
        for title, start in sorted(pair_records.items()):
            if start != derived_start:
                continue
            updated, found = _plan_pair_start(
                title, usable[title], banners, derived_start, reports
            )
            if updated is not None:
                new_texts[title] = updated
                changes[title] = found
    elif pair_records:
        reports.append(
            "the stored records for the September pair disagree on "
            f"the start ({', '.join(sorted(pair_starts))}); "
            "both pages left unchanged"
        )
    return new_texts, changes, reports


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
        texts = baseline.fetch_texts(sorted(_TITLES))
    except RuntimeError as e:
        print(f"error: {e}")
        return 1
    banners = store.load_banners()
    new_texts, changes, reports = build_plan(texts, banners)

    items = []
    for title in _TITLES:
        if title not in new_texts:
            continue
        print(f"PLAN {title}:")
        for change in changes[title]:
            print(f"  {change}")
        diff = difflib.unified_diff(
            texts[title].splitlines(),
            new_texts[title].splitlines(),
            fromfile=title,
            tofile=f"{title} (fixed)",
            lineterm="",
        )
        for line in diff:
            print(f"  {line}")
        items.append(
            PageEditItem(
                title=title,
                text=new_texts[title],
                base_text=texts[title],
                summary_key=SUMMARY_KEY,
                tag=f"period fix {title}",
            )
        )
    for title in _TITLES:
        if title not in new_texts and texts.get(title):
            print(f"OK {title}: no change planned")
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
        f"{mode}: {len(new_texts)} page(s) to change, "
        f"{len(reports)} report(s)"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
