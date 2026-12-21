# SPDX-License-Identifier: CC0-1.0

"""Build banner records from the dumped English posts.

The English site is authoritative. Full announcements come from
recruitment sections; compact mentions in other posts corroborate
them. A banner announced only by a mention has no complete featured
list and becomes an exception instead of a page candidate.
"""

import datetime
from pathlib import Path

import yaml

from pipelines.news import parse

_MAINTENANCE_EXCEPTIONS = (
    Path(__file__).parent / "maintenance_exceptions.yaml"
)


def _iso(moment, offset):
    return f"{moment:%Y-%m-%dT%H:%M}{offset}"


def _resolve_period(announcement, windows, offset):
    """Resolve one announcement's stated period to ISO timestamps.

    Returns (stated_start, start_iso, end_iso, problems). An "after
    maintenance" start resolves to the end of the maintenance window
    that starts on the stated date.
    """
    problems = []
    start, start_after = parse.parse_datetime(announcement["start_raw"])
    end, _ = parse.parse_datetime(announcement["end_raw"])
    # The end is recorded even when the start cannot be resolved: it
    # still identifies the run for cross-language linking
    end_iso = _iso(end, offset) if isinstance(end, datetime.datetime) else ""
    if not end_iso:
        problems.append(f"end has no time: {announcement['end_raw']!r}")
    if start is None:
        problems.append(f"unparsed start: {announcement['start_raw']!r}")
        return "", "", end_iso, problems
    stated_start = f"{start:%Y-%m-%d}"
    if start_after:
        candidates = [w for w in windows if f"{w[0]:%Y-%m-%d}" == stated_start]
        if len(candidates) != 1:
            problems.append(
                f"start is after maintenance on {stated_start} but "
                f"{len(candidates)} maintenance windows start that day"
            )
            return stated_start, "", end_iso, problems
        start_dt = candidates[0][1]
    elif isinstance(start, datetime.datetime):
        start_dt = start
    else:
        problems.append(f"start has no time: {announcement['start_raw']!r}")
        return stated_start, "", end_iso, problems
    return stated_start, _iso(start_dt, offset), end_iso, problems


def _new_banner(announcement, post, windows, offset):
    stated_start, start_iso, end_iso, problems = _resolve_period(
        announcement, windows, offset
    )
    problems = [*announcement.get("problems", []), *problems]
    return {
        "banner_key": f"{announcement['name']}|{stated_start}",
        "name": announcement["name"],
        "kind": announcement["kind"],
        "stated_start": stated_start,
        "start_iso": start_iso,
        "end_iso": end_iso,
        "featured": announcement["featured"],
        "image_url": announcement["image_url"],
        "en_post_id": post["post_id"],
        "jp_post_id": None,
        "tw_post_id": None,
        "localized_names": {},
        "rerun": False,
        "status": "exception" if problems else "extracted",
        "exception": "; ".join(problems),
        "page_title": "",
    }


def load_maintenance_exceptions(path=None):
    """Return operator-supplied maintenance windows as datetimes"""
    path = Path(path or _MAINTENANCE_EXCEPTIONS)
    if not path.exists():
        return []
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or []
    return [
        (
            datetime.datetime.fromisoformat(str(entry["start"])),
            datetime.datetime.fromisoformat(str(entry["end"])),
        )
        for entry in data
    ]


def build_banners(posts, offset, maintenance_exceptions=None):
    """Return (banners, exceptions) extracted from English posts.

    Banners are dictionaries ready for news.store.save_banners, plus a
    private "_full" entry that marks a complete announcement.
    Exceptions are human-readable strings for the run report.
    """
    windows = []
    texts = {}
    for post in posts:
        blocks = parse.content_blocks(post["content_html"])
        texts[post["post_id"]] = (blocks, parse.blocks_text(blocks))
        window = parse.extract_maintenance_window(texts[post["post_id"]][1])
        if window:
            windows.append(window)

    # Operator windows are more accurate than the maintenance post,
    # so one replaces a post window starting the same day
    exceptions = (
        load_maintenance_exceptions()
        if maintenance_exceptions is None
        else maintenance_exceptions
    )
    exception_days = {f"{start:%Y-%m-%d}" for start, _ in exceptions}
    windows = [
        window for window in windows
        if f"{window[0]:%Y-%m-%d}" not in exception_days
    ] + list(exceptions)

    banners = {}
    exceptions = []
    ordered = sorted(posts, key=lambda p: p["publish_ms"] or 0)
    # Full announcements first, so mentions always merge into them
    for post in ordered:
        blocks, _ = texts[post["post_id"]]
        for announcement in parse.extract_recruitment(blocks):
            banner = _new_banner(announcement, post, windows, offset)
            key = banner["banner_key"]
            existing = banners.get(key)
            if existing is None:
                banners[key] = banner
                continue
            # A banner can be announced in more than one post. A
            # complete announcement wins over an incomplete one; two
            # complete announcements must agree
            if existing["status"] == "exception":
                if banner["status"] != "exception":
                    banners[key] = banner
                continue
            if banner["status"] == "exception":
                continue
            if (
                existing["start_iso"] != banner["start_iso"]
                or existing["end_iso"] != banner["end_iso"]
                or existing["featured"] != banner["featured"]
            ):
                existing["status"] = "exception"
                existing["exception"] = (
                    f"conflicting announcements in posts "
                    f"{existing['en_post_id']} and {post['post_id']}"
                )
    for post in ordered:
        _, text = texts[post["post_id"]]
        for mention in parse.extract_mentions(text):
            _merge_mention(mention, post, banners, windows, offset,
                           exceptions)
    for banner in banners.values():
        if banner["status"] == "exception":
            exceptions.append(
                f"{banner['name']} ({banner['stated_start']}): "
                f"{banner['exception']}"
            )
    return list(banners.values()), exceptions


def _merge_mention(mention, post, banners, windows, offset, exceptions):
    """Corroborate one compact mention against the known banners."""
    stated_start = ""
    if mention["start_raw"]:
        start, _ = parse.parse_datetime(mention["start_raw"])
        if start is not None:
            stated_start = f"{start:%Y-%m-%d}"
    candidates = [
        banner
        for banner in banners.values()
        if banner["name"] == mention["name"]
        and (not stated_start or banner["stated_start"] == stated_start)
    ]
    if len(candidates) > 1:
        # A mention without a usable date cannot be attributed to one
        # run of a series; it corroborates nothing and conflicts with
        # nothing
        return
    match = candidates[0] if candidates else None
    if match is not None:
        if match["featured"] and mention["five_star"] != match["featured"][0]:
            exceptions.append(
                f"{mention['name']}: mention in post {post['post_id']} "
                f"names ★5 {mention['five_star']}, announcement names "
                f"{match['featured'][0]}"
            )
        return
    announcement = {
        "name": mention["name"],
        "kind": mention["kind"],
        "image_url": "",
        "start_raw": mention["start_raw"],
        "end_raw": mention["end_raw"],
        "featured": [mention["five_star"]] if mention["five_star"] else [],
        "problems": [
            "announced only in a compact mention; "
            "the featured list is incomplete"
        ],
    }
    banner = _new_banner(announcement, post, windows, offset)
    banner["status"] = "exception"
    banners[banner["banner_key"]] = banner
