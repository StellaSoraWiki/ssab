# SPDX-License-Identifier: CC0-1.0

"""Dump official news posts, extract banners, and update banner pages.

Stages run in order: dump, extract, plan, apply, verify. The run
command performs dump, extract, and plan without writing to the wiki.
The runtime drives the dump stage through the source registry, and
apply writes through the publisher, which uses only the edit
summaries in edit-summaries.yaml.

Usage: python -m pipelines.news.main run --backfill
"""

import argparse
import sys

from pipelines.news import baseline, extract, generate, link, series, store
from connectors import official_news
from core.config import load_flags
from core.contracts import Plan
from core.publisher import Publisher, SummaryError
from core.runtime import Runtime
from core.storage import load_json, save_json
from core.wiki import load_summaries

_FLAGS = load_flags("sources/news")
_SWITCHES = _FLAGS["switches"]
_OFFSET = _FLAGS["banner_utc_offset"]
_PLAN_NAME = "news_plan.json"
_SUMMARY_KEYS = (
    "banner_file_upload",
    "banner_page_create",
    "banner_page_add_prev",
    "banner_page_add_next",
    "banner_page_add_alongside",
    "banner_series_create",
)
_ADAPTERS = {"official_news": official_news}


class _NewsSink:
    """Store sink that persists raw records through the news store."""

    def known_ids(self, source):
        return store.known_post_ids(source)

    def load_state(self, source):
        return store.load_state(source)

    def save_state(self, source, state):
        store.save_state(source, state)

    def save_records(self, records):
        store.save_posts([record.payload for record in records])


def stage_dump(backfill=False):
    """Poll every enabled news source into the database."""
    if not _SWITCHES["dump"]:
        print("dump stage is disabled in flags/sources/news.yaml")
        return 0
    runtime = Runtime(_ADAPTERS, _NewsSink())
    return runtime.poll_area(
        "news",
        backfill=backfill,
        pause_seconds=_FLAGS["detail_pause_seconds"],
        page_size=_FLAGS["list_page_size"],
        max_pages=None if backfill else _FLAGS["incremental_pages"],
    )


def stage_extract():
    """Extract banner records from the dumped posts."""
    if not _SWITCHES["extract"]:
        print("extract stage is disabled in flags/sources/news.yaml")
        return 0
    posts = store.load_posts()
    en_posts = [post for post in posts if post["language"] == "en"]
    banners, exceptions = extract.build_banners(en_posts, _OFFSET)
    exceptions += link.cross_link(banners, posts)
    store.save_banners(banners)
    created = sum(1 for b in banners if b["status"] != "exception")
    print(
        f"extract: {len(banners)} banner(s), {created} complete, "
        f"{len(banners) - created} exception(s)"
    )
    for exception in exceptions:
        print(f"EXCEPTION {exception}")
    return 0


def stage_plan():
    """Build the wiki creation plan and save it for review."""
    if not _SWITCHES["generate"]:
        print("generate stage is disabled in flags/sources/news.yaml")
        return 0
    banners = store.load_banners()
    texts = baseline.load_baseline_texts()
    wiki_pages = baseline.parse_baseline(texts)
    plan = generate.build_plan(banners, wiki_pages, _OFFSET)
    store.save_banners(banners)
    kept_uploads = []
    for upload in plan["uploads"]:
        if baseline.file_exists(upload["file"]):
            print(f"plan: file already on the wiki, skipped: {upload['file']}")
        else:
            kept_uploads.append(upload)
    plan["uploads"] = kept_uploads
    creations, reports = series.plan_series_pages(
        texts,
        set(baseline.series_page_titles()),
        series.stored_features(banners),
    )
    if creations:
        # A series title can exist as a page without the series
        # template; never overwrite a page that is already there
        existing = baseline.fetch_texts(sorted(creations))
        for name in sorted(creations):
            if existing.get(name) is not None:
                reports.append(
                    (
                        name,
                        "page exists without BannerSeriesTop; "
                        "not overwritten",
                    )
                )
                del creations[name]
    plan["series_creates"] = [
        {"title": name, "text": text, "runs": run_titles}
        for name, (text, run_titles) in sorted(creations.items())
    ]
    plan["exceptions"] += [
        f"{name} (series): {reason}" for name, reason in reports
    ]
    plan = Plan.from_dict(plan)
    save_json(_PLAN_NAME, plan.to_dict())
    Publisher.print_plan(plan)
    return 0


def _post_links():
    """Map English post IDs to their news page URLs."""
    return {
        post["post_id"]: post["link"]
        for post in store.load_posts()
        if post["language"] == "en"
    }


def _mark_created(item):
    store.set_banner_status(item.banner_key, "created")


def stage_apply():
    """Apply the saved plan to the wiki through the publisher."""
    if not _SWITCHES["upload"]:
        print("upload stage is disabled in flags/sources/news.yaml")
        return 0
    if not load_flags("sources/posts")["switches"]["wiki_writes"]:
        print("wiki writes are disabled in flags/sources/posts.yaml")
        return 0
    summaries = load_summaries()
    try:
        publisher = Publisher(
            summaries,
            _SUMMARY_KEYS,
            file_exists=baseline.file_exists,
            apply_link_edit=baseline.apply_link_edit,
            verify_series=series.history_renders,
            on_page_created=_mark_created,
        )
        plan = Plan.from_dict(load_json(_PLAN_NAME))
        publisher.apply(plan, _post_links())
    except SummaryError as exc:
        print(
            f"STOP: summaries missing from edit-summaries.yaml: "
            f"{exc.missing}"
        )
        return 1
    return 0


def stage_verify():
    """Report which banners the Main Page current window now holds.

    Mirrors the Bucket query in Template:MainPage/Current: a banner
    shows when its start is before tomorrow and its end is after now.
    The rendered Main Page is checked for each banner's series name.
    """
    import datetime

    from core.wiki import api_get

    wiki_pages = baseline.load_baseline()
    now = datetime.datetime.now(datetime.timezone.utc)
    tomorrow = now + datetime.timedelta(days=1)
    shown = []
    for title, data in sorted(wiki_pages.items()):
        try:
            start = datetime.datetime.fromisoformat(data["start"])
            end = datetime.datetime.fromisoformat(data["end"])
        except (KeyError, ValueError):
            continue
        if start < tomorrow and end > now:
            shown.append((title, data.get("series", "")))
    print(f"verify: {len(shown)} banner(s) in the current window:")
    parsed = api_get(
        {"action": "parse", "page": "Stella Sora Wiki", "prop": "text"}
    )
    html = parsed["parse"]["text"]
    for title, series in shown:
        # The card renders each banner's series name and period; its
        # page link uses the start date, which can differ from the
        # page title's stated date for after-maintenance starts
        on_main_page = series.replace(" ", "_") in html
        print(
            f"CURRENT {title} "
            f"({'on the Main Page' if on_main_page else 'NOT on the Main Page'})"
        )
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "stage",
        choices=("dump", "extract", "plan", "apply", "verify", "run"),
    )
    parser.add_argument(
        "--backfill",
        action="store_true",
        help="dump every post instead of stopping at known posts",
    )
    args = parser.parse_args(argv)
    if args.stage == "dump":
        return stage_dump(args.backfill)
    if args.stage == "extract":
        return stage_extract()
    if args.stage == "plan":
        return stage_plan()
    if args.stage == "apply":
        return stage_apply()
    if args.stage == "verify":
        return stage_verify()
    return Runtime.run_stages(
        [
            lambda: stage_dump(args.backfill),
            stage_extract,
            stage_plan,
        ]
    )


if __name__ == "__main__":
    sys.exit(main())
