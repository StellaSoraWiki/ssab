# SPDX-License-Identifier: CC0-1.0

"""Render banner pages and build the wiki creation plan.

Prev and next links follow segregated tracks. A series with three or
more runs is a rotating series and chains within itself. Other banners
chain by kind, with reruns of a series kept apart from first runs, so
a rerun is never the previous or next banner of a first run. Alongside
links join the banners announced together in one post, or, failing
that, banners that share an identical window.
"""

import os
import re

from core import wikitext
from core.config import load_flags

_FLAGS = load_flags("sources/news")
_TYPE_NAMES = dict(_FLAGS["type_names"])


def page_title(banner):
    """Return the wiki page title for one banner run."""
    return _FLAGS["page_title_template"].format(**banner)


def image_file_name(banner):
    """Return the wiki file name for one banner's cover image."""
    extension = os.path.splitext(banner["image_url"].split("?")[0])[1]
    return _FLAGS["image_file_template"].format(
        extension=extension, **banner
    )


def _time_template(iso, offset):
    date, _, time = iso.partition("T")
    clock = time.replace(offset, "")
    label = f"UTC{int(offset.partition(':')[0]):+d}".replace("-", "–")
    return _FLAGS["time_template"].format(
        date=date, clock=clock, offset=offset, offset_label=label
    )


def render_page(banner, prev_title, alongside_titles, next_title, offset):
    """Render the full wikitext for one new banner page."""
    type_name = _TYPE_NAMES[banner["kind"]]
    lines = [
        "{{BannerData",
        f"| image = {image_file_name(banner)}",
        f"| type = {type_name}",
        f"| series = {banner['name']}",
        f"| start = {banner['start_iso']}",
        f"| end = {banner['end_iso']}",
    ]
    if prev_title:
        lines.append(f"| prev = [[{prev_title}]]")
    if alongside_titles:
        joined = "<br>".join(f"[[{title}]]" for title in alongside_titles)
        lines.append(f"| alongside = {joined}")
    if next_title:
        lines.append(f"| next = [[{next_title}]]")
    drops = "|".join(banner["featured"])
    if banner["kind"] == "disc":
        drops += "|type=disc"
    lines += [
        _FLAGS["intro_template"].format(
            name=banner["name"], type_name=type_name
        ),
        "",
        "== Duration ==",
        _FLAGS["duration_template"].format(
            start=_time_template(banner["start_iso"], offset),
            end=_time_template(banner["end_iso"], offset),
            start_iso=banner["start_iso"],
            end_iso=banner["end_iso"],
        ),
        "",
        "== Item list ==",
        "=== Featured ===",
        _FLAGS["drops_template"].format(drops=drops),
        "",
    ]
    return "\n".join(lines)


def _baseline_runs(wiki_pages):
    """Convert parsed wiki banner pages into run records."""
    runs = []
    for title, data in wiki_pages.items():
        type_name = data.get("type", "")
        kind = ""
        if "Trekker" in type_name:
            kind = "trekker"
        elif "Disc" in type_name:
            kind = "disc"
        if not kind or "Limited" not in type_name:
            continue
        runs.append(
            {
                "title": title,
                "name": data.get("series", title.rsplit("/", 1)[0]),
                "kind": kind,
                "start_iso": data.get("start", ""),
                "end_iso": data.get("end", ""),
                "exists": True,
                "prev": _link_target(data.get("prev", "")),
                "next": _link_target(data.get("next", "")),
                "alongside": _link_targets(data.get("alongside", "")),
                "en_post_id": None,
                "banner": None,
                "rerun": False,
                "baseline": True,
            }
        )
    return runs


def _normalized(name):
    """A series name with case and punctuation removed."""
    return re.sub(r"[^a-z0-9]", "", name.lower())


def _link_target(value):
    titles = wikitext.wikilink_titles(value or "")
    return titles[0] if titles else ""


def _link_targets(value):
    return wikitext.wikilink_titles(value or "")


def _assign_tracks(runs):
    """Set each run's track key and rerun flag in place."""
    by_series = {}
    for run in runs:
        by_series.setdefault(run["name"], []).append(run)
    for series, group in by_series.items():
        group.sort(key=lambda r: (r["start_iso"], r["title"]))
        for index, run in enumerate(group):
            run["rerun"] = index > 0
            if len(group) >= 3:
                run["track"] = ("series", series)
            else:
                run["track"] = (
                    run["kind"],
                    "rerun" if run["rerun"] else "exclusive",
                )


def _neighbors(runs):
    """Set each run's prev and next titles from its track order."""
    by_track = {}
    for run in runs:
        by_track.setdefault(run["track"], []).append(run)
    for group in by_track.values():
        group.sort(key=lambda r: (r["start_iso"], r["title"]))
        for index, run in enumerate(group):
            run["prev_title"] = (
                group[index - 1]["title"] if index > 0 else ""
            )
            run["next_title"] = (
                group[index + 1]["title"]
                if index + 1 < len(group)
                else ""
            )


def _alongside_titles(run, runs):
    """Titles of the banners that run alongside one run."""
    partners = [
        other
        for other in runs
        if other is not run
        and run.get("en_post_id")
        and other.get("en_post_id") == run["en_post_id"]
    ]
    if not partners:
        partners = [
            other
            for other in runs
            if other is not run
            and other["start_iso"] == run["start_iso"]
            and other["end_iso"] == run["end_iso"]
            and other["start_iso"]
        ]
    return sorted(partner["title"] for partner in partners)


def build_plan(banners, wiki_pages, offset):
    """Build the creation plan for the extracted banners.

    wiki_pages maps existing page titles to their parsed BannerData
    parameters. The plan lists image uploads, page creations with
    their rendered text, link edits to existing pages, and exceptions.
    Nothing in the plan touches a page that already exists except the
    listed link edits.
    """
    runs = _baseline_runs(wiki_pages)
    by_title = {run["title"]: run for run in runs}
    notes = []
    for banner in banners:
        title = page_title(banner)
        existing = by_title.get(title)
        if existing is None:
            # A hand-made page can sit a day off the stated date, and
            # its series name can differ in case or punctuation; a
            # baseline run of the same series with a shared window
            # edge is the same banner
            candidates = [
                run
                for run in runs
                if run["baseline"]
                and _normalized(run["name"]) == _normalized(banner["name"])
                and banner["start_iso"]
                and (
                    run["start_iso"] == banner["start_iso"]
                    or run["end_iso"] == banner["end_iso"]
                )
            ]
            if len(candidates) == 1:
                existing = candidates[0]
                notes.append(
                    f"{title}: matched existing page {existing['title']} "
                    f"by series and window"
                )
        if existing is None and banner["start_iso"]:
            # The same run under a different series name: kind and
            # full window still identify it
            candidates = [
                run
                for run in runs
                if run["baseline"]
                and run["kind"] == banner["kind"]
                and run["start_iso"] == banner["start_iso"]
                and run["end_iso"] == banner["end_iso"]
            ]
            if len(candidates) == 1:
                existing = candidates[0]
                notes.append(
                    f"{title}: matched existing page {existing['title']} "
                    f"by kind and window; the series name differs"
                )
        run = {
            "title": title,
            "name": banner["name"],
            "kind": banner["kind"],
            "start_iso": banner["start_iso"],
            "end_iso": banner["end_iso"],
            "exists": existing is not None,
            "prev": "",
            "next": "",
            "alongside": [],
            "en_post_id": banner["en_post_id"],
            "banner": banner,
            "rerun": False,
            "baseline": False,
        }
        if run["exists"]:
            existing["en_post_id"] = banner["en_post_id"]
            existing["banner"] = banner
            banner["page_title"] = existing["title"]
        else:
            runs.append(run)
            by_title[title] = run
    # Exception banners get no page, so they take no part in linking
    # or in track assignment
    linkable = [
        run
        for run in runs
        if run["exists"]
        or (run["banner"] and run["banner"]["status"] != "exception")
    ]
    _assign_tracks(linkable)
    _neighbors(linkable)

    plan = {
        "uploads": [],
        "creates": [],
        "link_edits": [],
        "exceptions": [],
        "notes": notes,
    }
    planned_files = set()
    for run in sorted(runs, key=lambda r: (r["start_iso"], r["title"])):
        banner = run["banner"]
        if banner is not None:
            banner["rerun"] = run["rerun"]
            banner["page_title"] = run["title"]
        if run["exists"] or banner is None:
            continue
        if banner["status"] == "exception":
            plan["exceptions"].append(
                f"{run['title']}: {banner['exception']}"
            )
            # Roadmap posts often announce a run with drifted dates
            # before its recruitment post; name the likely match
            for other in banners:
                if (
                    other["status"] != "exception"
                    and other["name"] == banner["name"]
                    and other["featured"]
                    and banner["featured"]
                    and other["featured"][0] == banner["featured"][0]
                ):
                    plan["notes"].append(
                        f"{run['title']}: no page; the complete "
                        f"announcement of this run is "
                        f"{other['name']}/{other['stated_start']}"
                    )
                    break
            continue
        alongside = _alongside_titles(run, linkable)
        file_name = image_file_name(banner)
        if file_name not in planned_files:
            planned_files.add(file_name)
            plan["uploads"].append(
                {
                    "file": file_name,
                    "image_url": banner["image_url"],
                    "en_post_id": banner["en_post_id"],
                }
            )
        plan["creates"].append(
            {
                "title": run["title"],
                "banner_key": banner["banner_key"],
                "text": render_page(
                    banner,
                    run["prev_title"],
                    alongside,
                    run["next_title"],
                    offset,
                ),
            }
        )
        plan["link_edits"].extend(
            _link_edits(run, by_title, linkable, plan["exceptions"])
        )
    return plan


def _link_edits(run, by_title, runs, exceptions):
    """Link edits that connect one new page to its existing neighbors."""
    edits = []
    prev_run = by_title.get(run["prev_title"])
    if prev_run is not None and prev_run["exists"]:
        current = prev_run["next"]
        if current == run["title"]:
            pass
        elif not current:
            edits.append(
                {
                    "title": prev_run["title"],
                    "field": "next",
                    "value": run["title"],
                    "mode": "set",
                    "summary_key": _FLAGS["link_summary_keys"]["next"],
                }
            )
        else:
            exceptions.append(
                f"{prev_run['title']}: next already links to {current}, "
                f"not to new page {run['title']}"
            )
    next_run = by_title.get(run["next_title"])
    if next_run is not None and next_run["exists"]:
        current = next_run["prev"]
        if current == run["title"]:
            pass
        elif not current or current == run["prev_title"]:
            edits.append(
                {
                    "title": next_run["title"],
                    "field": "prev",
                    "value": run["title"],
                    "mode": "set",
                    "summary_key": _FLAGS["link_summary_keys"]["prev"],
                }
            )
        else:
            exceptions.append(
                f"{next_run['title']}: prev already links to {current}, "
                f"not to new page {run['title']}"
            )
    for title in _alongside_titles(run, runs):
        other = by_title[title]
        if other["exists"] and run["title"] not in other["alongside"]:
            edits.append(
                {
                    "title": title,
                    "field": "alongside",
                    "value": run["title"],
                    "mode": "append",
                    "summary_key": _FLAGS["link_summary_keys"]["alongside"],
                }
            )
    return edits
