"""Dump official news posts, extract banners, and update banner pages.

Stages run in order: dump, extract, plan, apply, verify. The run
command performs dump, extract, and plan without writing to the wiki.
Apply is the only stage that writes to the wiki, and it uses only the
edit summaries in edit-summaries.yaml.

Usage: python -m pipelines.news.main run --backfill
"""

import argparse
import sys
import time

from pipelines.news import baseline, extract, generate, link, series, store
from shared import registry
from connectors import official_news
from shared.config import load_flags
from shared.media import curl_cached
from shared.storage import load_json, save_json
from shared.wiki import live_text, load_summaries, login_wiki, wiki_client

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


def stage_dump(backfill=False):
    """Poll every enabled news source into the database."""
    if not _SWITCHES["dump"]:
        print("dump stage is disabled in flags/sources/news.yaml")
        return 0
    sources = registry.load_sources("news", enabled_only=True)
    total = 0
    failed = []
    for key, definition in sources.items():
        adapter = _ADAPTERS[definition["kind"]]
        state = store.load_state(key)
        if not state:
            state = {"seen_ids": sorted(store.known_post_ids(key))}
        known = set(state["seen_ids"])
        batch = []

        def on_record(record):
            batch.append(record)
            if len(batch) >= 25:
                store.save_posts(batch)
                known.update(r["post_id"] for r in batch)
                store.save_state(key, {"seen_ids": sorted(known)})
                batch.clear()

        next_state = None
        try:
            _, next_state = adapter.poll(
                key,
                definition,
                state,
                backfill=backfill,
                pause_seconds=_FLAGS["detail_pause_seconds"],
                page_size=_FLAGS["list_page_size"],
                max_pages=None if backfill else _FLAGS["incremental_pages"],
                on_record=on_record,
            )
        except RuntimeError as exc:
            # One failing site must not stop the others; its state is
            # saved as far as it got, so a later run resumes it
            failed.append(key)
            print(f"{key}: FAILED: {exc}")
        finally:
            if batch:
                store.save_posts(batch)
                known.update(r["post_id"] for r in batch)
                batch.clear()
            store.save_state(key, {"seen_ids": sorted(known)})
        if next_state is not None:
            store.save_state(key, next_state)
        count = len(store.known_post_ids(key))
        total += count
        print(f"{key}: {count} post(s) stored")
    print(f"dump: {total} post(s) stored across all sources")
    if failed:
        print(f"dump: source(s) failed: {', '.join(failed)}")
        return 1
    return 0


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
    save_json(_PLAN_NAME, plan)
    print(
        f"plan: {len(plan['uploads'])} upload(s), "
        f"{len(plan['creates'])} page(s) to create, "
        f"{len(plan['series_creates'])} series page(s) to create, "
        f"{len(plan['link_edits'])} link edit(s), "
        f"{len(plan['exceptions'])} exception(s)"
    )
    for item in plan["creates"]:
        print(f"CREATE {item['title']}")
    for item in plan["series_creates"]:
        print(f"CREATE SERIES {item['title']}")
    for item in plan["uploads"]:
        print(f"UPLOAD {item['file']} <- {item['image_url']}")
    for item in plan["link_edits"]:
        print(
            f"EDIT {item['title']}: {item['field']} = [[{item['value']}]]"
        )
    for exception in plan["exceptions"]:
        print(f"EXCEPTION {exception}")
    for note in plan.get("notes", []):
        print(f"NOTE {note}")
    return 0


def _post_links():
    """Map English post IDs to their news page URLs."""
    return {
        post["post_id"]: post["link"]
        for post in store.load_posts()
        if post["language"] == "en"
    }


def stage_apply():
    """Apply the saved plan to the wiki."""
    if not _SWITCHES["upload"]:
        print("upload stage is disabled in flags/sources/news.yaml")
        return 0
    summaries = load_summaries()
    missing = [key for key in _SUMMARY_KEYS if key not in summaries]
    if missing:
        print(f"STOP: summaries missing from edit-summaries.yaml: {missing}")
        return 1
    plan = load_json(_PLAN_NAME)
    site = wiki_client().Site()
    login_wiki(site)
    links = _post_links()
    done = {
        "uploads": 0,
        "creates": 0,
        "series_creates": 0,
        "link_edits": 0,
    }

    for upload in plan["uploads"]:
        name = upload["file"]
        if baseline.file_exists(name):
            print(f"SKIP upload, file exists: {name}")
            continue
        path = curl_cached(upload["image_url"], name)
        text = (
            "== Summary ==\n"
            f"Retrieved from {links[upload['en_post_id']]}"
        )
        page = wiki_client().FilePage(site, name)
        page.upload(
            path,
            comment=summaries["banner_file_upload"],
            text=text,
            ignore_warnings=True,
        )
        done["uploads"] += 1
        print(f"UPLOADED {name}")

    for item in plan["creates"]:
        if live_text(item["title"]) is not None:
            print(f"SKIP create, page exists: {item['title']}")
            continue
        page = wiki_client().Page(site, item["title"])
        page.text = item["text"]
        page.save(summary=summaries["banner_page_create"])
        store.set_banner_status(item["banner_key"], "created")
        done["creates"] += 1
        print(f"CREATED {item['title']}")

    for item in plan.get("series_creates", []):
        if live_text(item["title"]) is not None:
            print(f"SKIP series create, page exists: {item['title']}")
            continue
        page = wiki_client().Page(site, item["title"])
        page.text = item["text"]
        page.save(summary=summaries["banner_series_create"])
        done["series_creates"] += 1
        print(f"CREATED SERIES {item['title']}")
        if series.history_renders(item["title"], item["runs"]):
            print(
                f"VERIFIED {item['title']}: History lists "
                f"{len(item['runs'])} run(s)"
            )
        else:
            print(
                f"REPORT {item['title']}: History does not list "
                "its runs yet"
            )

    for edit in plan["link_edits"]:
        text = live_text(edit["title"])
        if text is None:
            print(f"SKIP edit, page missing: {edit['title']}")
            continue
        new_text = baseline.apply_link_edit(
            text, edit["field"], edit["value"], edit["mode"]
        )
        if new_text is None:
            print(
                f"SKIP edit, nothing to change: {edit['title']} "
                f"{edit['field']}"
            )
            continue
        page = wiki_client().Page(site, edit["title"])
        page.text = new_text
        page.save(summary=summaries[edit["summary_key"]])
        done["link_edits"] += 1
        print(f"EDITED {edit['title']}: {edit['field']} = [[{edit['value']}]]")
        time.sleep(1)
    print(
        f"apply: {done['uploads']} upload(s), {done['creates']} page(s), "
        f"{done['series_creates']} series page(s), "
        f"{done['link_edits']} link edit(s)"
    )
    return 0


def stage_verify():
    """Report which banners the Main Page current window now holds.

    Mirrors the Bucket query in Template:MainPage/Current: a banner
    shows when its start is before tomorrow and its end is after now.
    The rendered Main Page is checked for each banner's series name.
    """
    import datetime

    from shared.wiki import api_get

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
    result = stage_dump(args.backfill)
    if result:
        return result
    result = stage_extract()
    if result:
        return result
    return stage_plan()


if __name__ == "__main__":
    sys.exit(main())
