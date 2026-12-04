"""Plan banner series pages for the series named by banner pages.

Every banner page names a series in its {{BannerData}} block, and
each series has a series page built from {{BannerSeriesTop}} and
{{BannerSeriesHistory}}. The plan creates a page for each series
that lacks one and never overwrites an existing page.

The feature parameter is the featured item shared by every run of
the series: the first {{BannerDrops}} item on each banner page,
cross-checked against the featured list stored for the banner. A
rotating series (three or more runs, the threshold generate uses
for track assignment) has no fixed featured item, so its page
carries no feature. A series whose runs carry more than one banner
type, whose featured item cannot be confirmed from the database,
or whose runs disagree without being a rotating series is reported
instead of guessed.
"""

import time

from news import baseline
from shared.config import load_flags
from shared.wiki import api_get

_COMMON = load_flags("common")

# A series with at least this many runs is a rotating series
_ROTATING_RUNS = 3


def first_drop(text):
    """First featured item of a banner page's {{BannerDrops}} block."""
    span = baseline.template_span(text, "BannerDrops")
    if span is None:
        return None
    for part in baseline.split_top_level(span[2]):
        item = part.strip()
        if item and not item.lower().startswith("type"):
            return item
    return None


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


def stored_features(banners):
    """Map each banner name to the stored first featured items."""
    stored = {}
    for banner in banners:
        if banner["featured"]:
            stored.setdefault(banner["name"], set()).add(
                banner["featured"][0]
            )
    return stored


def plan_series_pages(banner_texts, series_pages, stored):
    """(creations, reports) for every series named by a banner page.

    banner_texts maps banner page titles to their wikitext.
    series_pages holds the titles that already carry a series page.
    stored maps a series name to the first featured items stored
    for its banners. creations maps a series name to (page text,
    run titles); reports lists (series, reason) pairs that cannot
    be planned safely.
    """
    runs = {}
    for title in sorted(banner_texts):
        text = banner_texts[title]
        if text is None:
            continue
        span = baseline.template_span(text, "BannerData")
        if span is None:
            continue
        data = baseline.parse_params(span[2])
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
        types = {kind for _, kind, _ in group}
        if len(types) != 1:
            reports.append(
                (series, f"runs carry more than one type: {sorted(types)}")
            )
            continue
        banner_type = group[0][1]
        run_titles = [title for title, _, _ in group]
        firsts = {first for _, _, first in group}
        if None in firsts:
            reports.append((series, "a run has no featured item to read"))
            continue
        if len(firsts) > 1:
            if len(group) < _ROTATING_RUNS:
                reports.append(
                    (
                        series,
                        "runs disagree on the featured item: "
                        f"{sorted(firsts)}",
                    )
                )
                continue
            # A rotating series has no fixed featured item
            creations[series] = (
                series_page_text(banner_type, ""),
                run_titles,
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
            series_page_text(banner_type, feature),
            run_titles,
        )
    return creations, reports


def history_renders(title, run_titles):
    """True when the parsed series page links every run in its History."""
    for attempt in range(3):
        data = api_get(
            {
                "action": "parse",
                "page": title,
                "prop": "text",
                "disableeditsection": "1",
            }
        )
        html = data["parse"]["text"]
        if all(run in html for run in run_titles):
            return True
        if attempt < 2:
            time.sleep(_COMMON["retry_pause_seconds"])
    return False
