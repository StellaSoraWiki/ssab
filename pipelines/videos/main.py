# SPDX-License-Identifier: CC0-1.0

"""Attach official videos to Trekker, disc, and event pages.

Anchors come from pooled English posts; counterparts come from the
official YouTube channels (RSS in tracker runs, imported channel
listings for the backfill) and from Bilibili IDs in the Chinese
pool. Matching and rendering are pure pipeline stages; page edits
apply through the publisher with binned edit summaries.

Usage:
  python -m pipelines.videos.main import-listings DIR
  python -m pipelines.videos.main poll
  python -m pipelines.videos.main pilot [--apply]
  python -m pipelines.videos.main backfill [--apply] [--kind KIND]
"""

import argparse
import datetime
from pathlib import Path
import sys

from connectors import youtube
from core.config import load_flags
from core.contracts import PageEditItem, Plan
from core.publisher import Publisher, SummaryError
from core.runtime import Runtime
from core.storage import load_json, save_json
from core.wiki import live_text, load_summaries
from pipelines.videos import classify, match, render, store

_FLAGS = load_flags("sources/videos")
_SUMMARY_KEYS = tuple(_FLAGS["summary_keys"])
_KIND_SUMMARY = {
    "trekker_pv": "video_attach_trekker",
    "trekker_call": "video_attach_trekker",
    "guild_intro": "video_attach_trekker",
    "disc_preview": "video_attach_disc",
    "event_pv": "video_attach_event",
}
_PILOT_PAGES = set(_FLAGS["pilot_pages"])
_ADAPTERS = {"youtube_rss": youtube}


class _VideoSink:
    """Runtime sink that merges polled uploads into the store."""

    def __init__(self, uploads):
        self._uploads = uploads
        self._states = store.load_state().get("_poll", {})
        self.overruns = []

    def known_ids(self, source):
        language = source.rsplit("_", 1)[-1].upper()
        return {item["post_id"] for item in self._uploads[language]}

    def load_state(self, source):
        return self._states.get(source, {})

    def save_state(self, source, state):
        if state.get("window_overrun") and source not in self.overruns:
            self.overruns.append(source)
        self._states[source] = state
        saved = store.load_state()
        saved["_poll"] = self._states
        store.save_state(saved)

    def save_records(self, records):
        by_language = {}
        for record in records:
            by_language.setdefault(record.payload["language"], []).append(
                record.payload
            )
        for language, items in by_language.items():
            store.merge_uploads(self._uploads, language, items)
        store.save_uploads(self._uploads)


def stage_poll():
    """Poll the channel RSS feeds into the upload store."""
    uploads = store.load_uploads()
    sink = _VideoSink(uploads)
    runtime = Runtime(_ADAPTERS, sink)
    result = runtime.poll_area("videos")
    for source in sink.overruns:
        print(
            f"EXCEPTION youtube_rss {source}: feed window overran, "
            "uploads were skipped unseen"
        )
    return result or (1 if sink.overruns else 0)


def stage_import_listings(directory):
    """Import yt-dlp flat listings (LANG-videos.tsv, LANG-shorts.tsv).

    Each line is video ID, upload date as YYYYMMDD, and title. The
    listing is the backfill enumeration; tracker runs use RSS.
    """
    uploads = store.load_uploads()
    for language in store.LANGUAGES:
        records = []
        for form in ("videos", "shorts"):
            path = Path(directory) / f"{language}-{form}.tsv"
            if not path.exists():
                print(f"import: missing {path}")
                continue
            for line in path.read_text(encoding="utf-8").splitlines():
                parts = line.split("\t", 2)
                if len(parts) != 3:
                    continue
                video_id, date, title = parts
                published = (
                    f"{date[:4]}-{date[4:6]}-{date[6:8]}T00:00:00+00:00"
                    if len(date) == 8 and date.isdigit()
                    else ""
                )
                records.append(
                    {
                        "post_id": video_id,
                        "language": language,
                        "title": title,
                        "published": published,
                        "form": "shorts" if form == "shorts" else "watch",
                        "url": _FLAGS["watch_url_template"].format(video_id=video_id),
                    }
                )
        new = store.merge_uploads(uploads, language, records)
        print(f"import {language}: {len(records)} listed, {new} new")
    store.save_uploads(uploads)
    return 0


def _anchors():
    """Build anchors from the pooled English timeline."""
    try:
        posts = load_json("smp_posts_timeline_EN.json")
    except FileNotFoundError:
        posts = []
    anchors = []
    for post in posts:
        anchor = classify.classify_anchor(post)
        if anchor is not None:
            anchors.append(anchor)
    return anchors


def _cn_posts():
    """Return the pooled Chinese posts."""
    try:
        return load_json("cn_posts_bilibili.json").get("CN", [])
    except FileNotFoundError:
        return []


def _guild_anchors(uploads, aliases):
    """Build guild anchors from English guild shorts in the store."""
    anchors = []
    seen = set()
    for upload in uploads.get("EN", []):
        classified = classify.classify_upload(
            "EN", upload["title"], upload["form"]
        )
        if classified is None or classified[0] != "guild_intro":
            continue
        name = classified[1]
        if name in seen:
            continue
        seen.add(name)
        anchors.append(
            {
                "kind": "guild_intro",
                "name": name,
                "date": upload["published"],
                "post_id": upload["post_id"],
            }
        )
    return anchors


def _synthesized_anchors(uploads, aliases, known):
    """Anchors from classified EN uploads with no pooled anchor.

    Launch-era announcements predate the pools; the EN channel
    title carries the same kind, name, and date an anchor needs
    """
    anchors = []
    seen = set(known)
    for upload in uploads.get("EN", []):
        classified = classify.classify_upload(
            "EN", upload["title"], upload["form"])
        if classified is None or classified[0] in (
                "guild_intro", "out_of_scope"):
            continue
        kind, name = classified
        key = (kind, aliases.get(name, name))
        if key in seen:
            continue
        seen.add(key)
        anchors.append({
            "kind": kind,
            "name": name,
            "date": upload["published"],
            "post_id": upload["post_id"],
        })
    return anchors


def build_plan(pages=None, kinds=None, now=None,
               report_unmatched=True):
    """Match anchors and render page edits; return (plan, filed)."""
    aliases = match.load_aliases()
    uploads = store.load_uploads()
    anchors = _anchors() + _guild_anchors(uploads, aliases)
    known = {
        (a["kind"], aliases.get(a["name"], a["name"])) for a in anchors
    }
    anchors += _synthesized_anchors(uploads, aliases, known)
    if kinds:
        anchors = [a for a in anchors if a["kind"] in kinds]
    if pages:
        anchors = [
            a
            for a in anchors
            if aliases.get(a["name"], a["name"]) in pages
        ]
    result = match.match_anchors(
        anchors,
        uploads,
        _cn_posts(),
        aliases,
        now or datetime.datetime.now(datetime.timezone.utc),
        report_unmatched=report_unmatched,
        overrides=match.load_overrides(),
    )
    filed = result["filed"]
    # Group filed kinds by page for one edit per page
    by_page = {}
    for anchor_key, languages in filed.items():
        kind, page = anchor_key.split(":", 1)
        by_page.setdefault(page, {})[kind] = languages
    edits = []
    exceptions = list(result["exceptions"])
    for page in sorted(by_page):
        kinds_filed = by_page[page]
        text = live_text(page)
        if text is None:
            exceptions.append(f"{page}: page does not exist")
            continue
        if "disc_preview" in kinds_filed:
            new_text = render.render_disc_page(text, kinds_filed)
            summary_key = _FLAGS["page_summary_keys"]["disc"]
        elif "event_pv" in kinds_filed:
            new_text = render.render_event_page(text, kinds_filed)
            summary_key = _FLAGS["page_summary_keys"]["event"]
        else:
            new_text = render.render_trekker_page(text, kinds_filed)
            summary_key = _FLAGS["page_summary_keys"]["trekker"]
        if new_text != text:
            edits.append(
                PageEditItem(
                    title=page,
                    text=new_text,
                    base_text=text,
                    summary_key=summary_key,
                    tag="videos",
                )
            )
    plan = Plan(page_edits=tuple(edits), exceptions=tuple(exceptions))
    return plan, filed


def _print_diffs(plan):
    """Print a unified diff per planned page edit."""
    import difflib

    for item in plan.page_edits:
        print(f"EDIT PAGE {item.title}")
        diff = difflib.unified_diff(
            item.base_text.splitlines(),
            item.text.splitlines(),
            lineterm="",
            n=2,
        )
        for line in diff:
            print(line)
    for exception in plan.exceptions:
        print(f"EXCEPTION {exception}")


def stage_plan(pages=None, kinds=None, apply=False,
               report_unmatched=True):
    """Plan video edits, print diffs, and apply when asked."""
    plan, filed = build_plan(pages=pages, kinds=kinds,
                             report_unmatched=report_unmatched)
    save_json(store.PLAN_NAME, plan.to_dict())
    state = store.load_state()
    state["filed"] = filed
    store.save_state(state)
    _print_diffs(plan)
    print(
        f"plan: {len(plan.page_edits)} page edit(s), "
        f"{len(plan.exceptions)} exception(s)"
    )
    if not apply:
        return 0
    try:
        publisher = Publisher(
            load_summaries(),
            _SUMMARY_KEYS,
            file_exists=lambda name: False,
            apply_link_edit=lambda *args: None,
        )
    except SummaryError as exc:
        print(f"STOP: summaries missing: {exc.missing}")
        return 1
    results = publisher.apply_page_edits(list(plan.page_edits))
    print(f"apply: {sum(results)}/{len(results)} edit(s) applied")
    return 0 if all(results) else 1


def run_pass(apply=True):
    """Tracker pass: poll RSS, then plan and apply current anchors."""
    poll_result = stage_poll()
    plan_result = stage_plan(apply=apply)
    return poll_result or plan_result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "stage",
        choices=("import-listings", "poll", "pilot", "backfill"),
    )
    parser.add_argument("directory", nargs="?", default="")
    parser.add_argument("--apply", action="store_true")
    parser.add_argument("--kind", default="")
    args = parser.parse_args(argv)
    if args.stage == "import-listings":
        if not args.directory:
            parser.error("import-listings needs a directory")
        return stage_import_listings(args.directory)
    if args.stage == "poll":
        return stage_poll()
    if args.stage == "pilot":
        return stage_plan(pages=_PILOT_PAGES, apply=args.apply,
                          report_unmatched=False)
    kinds = {args.kind} if args.kind else None
    return stage_plan(kinds=kinds, apply=args.apply)


if __name__ == "__main__":
    sys.exit(main())
