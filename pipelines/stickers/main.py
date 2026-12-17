# SPDX-License-Identifier: CC0-1.0

"""Fetch, plan, and upload sticker packs.

This module is the composition root: it registers the source
connectors as fetch adapters and drives the fetch, match, and
plan stages. Fetching writes only local files and records.
Planning prints the upload plan and writes nothing. Uploading
plans by default and writes to the wiki only with --apply
while the wiki_writes kill switch is on.

Usage: python -m pipelines.stickers.main fetch 18
       python -m pipelines.stickers.main plan 18
       python -m pipelines.stickers.main upload 18 --apply
"""

import argparse
from pathlib import Path

from connectors import fankit, google_drive
from core import registry
from core.config import load_flags
from core.publisher import Publisher
from core.storage import DATA
from core.wiki import api_get, live_text, load_summaries
from pipelines.stickers import (
    characters,
    fetch,
    manifest,
    match,
    plan,
    sheet,
    silhouette,
    store,
)

_FLAGS = load_flags("sources/stickers")
_COMMON = load_flags("core/common")
_SWITCHES = _FLAGS["switches"]


def _drive_adapter(definition, locator):
    """Download one pack through a public Drive link."""
    if definition["options"]["locator"] == "file":
        file_id = locator["drive_file_id"]
        return {
            "archive": {
                "name": f"{file_id}{_FLAGS['archive_fallback_suffix']}",
                "data": google_drive.download_file(file_id),
            }
        }
    entries = google_drive.list_folder(locator["drive_folder_id"])
    return {
        "files": [
            {
                "name": entry["name"],
                "data": google_drive.download_file(entry["id"]),
            }
            for entry in entries
        ]
    }


def _fankit_adapter(definition, locator):
    """Download one pack archive from the fan-kit pack list."""
    title = definition["options"]["title_template"].format(
        pack=locator["fankit_pack"]
    )
    for row in fankit.list_packs(definition["endpoint"]):
        if row["title"] == title:
            if not row["download_url"]:
                raise RuntimeError(f"pack {title} has no archive")
            return {
                "archive": {
                    "name": Path(row["download_url"]).name,
                    "data": fankit.download_archive(
                        row["download_url"]
                    ),
                }
            }
    raise RuntimeError(f"pack {title} is not listed")


_ADAPTERS = {
    "google_drive": _drive_adapter,
    "fankit": _fankit_adapter,
}


def _sources_by_language():
    sources = {}
    for definition in registry.load_sources(
        "stickers", enabled_only=True
    ).values():
        sources[definition["language"]] = definition
    return sources


def stage_fetch(pack):
    """Fetch one pack and print its sheets and exceptions."""
    if not _SWITCHES["fetch"]:
        print("fetch stage is disabled in flags/sources/stickers.yaml")
        return 1
    pack_manifest = manifest.load_manifest(pack)
    report = fetch.fetch_pack(
        pack_manifest, _sources_by_language(), _ADAPTERS
    )
    for language, rows in report["files"].items():
        print(f"{language}: fetched {len(rows)} sticker(s)")
        print(f"{language}: sheet {report['sheets'][language]}")
    for exception in report["exceptions"]:
        print(f"EXCEPTION {exception}")
    return 0 if report["files"] else 1


def stage_sheet(pack):
    """Rebuild the verification sheets from the fetch record."""
    record = store.load_pack(pack)
    if record is None:
        print(f"pack {pack} has not been fetched")
        return 1
    for language, rows in record["files"].items():
        out = (
            DATA
            / _FLAGS["sheet_dir"]
            / _FLAGS["sheet_name"].format(
                pack=pack, language=language.lower()
            )
        )
        sheet.build_sheet([DATA / row["path"] for row in rows], out)
        print(f"{language}: sheet {out}")
    return 0


def _build_plan(pack):
    """Match counterparts and build the upload plan for a pack."""
    pack_manifest = manifest.load_manifest(pack)
    record = store.load_pack(pack)
    if record is None:
        raise RuntimeError(f"pack {pack} has not been fetched")
    en_files = [
        DATA / row["path"]
        for row in record["files"].get(_FLAGS["reference_language"])
        or []
    ]
    matches = {}
    if _SWITCHES["match"]:
        for language in _FLAGS["counterpart_languages"]:
            entries = record["files"].get(language)
            if entries and en_files:
                matches[language] = match.match_counterparts(
                    en_files,
                    [DATA / row["path"] for row in entries],
                    silhouette_scorer=silhouette.match_silhouettes,
                )
    extra_exceptions = []
    if not pack_manifest.get("stickers"):
        # Character names resolve from the generated name
        # table through the named counterpart files; the
        # manifest list, when present, stays authoritative
        rows, extra_exceptions = characters.derive_rows(
            record, matches
        )
        if rows:
            pack_manifest = {**pack_manifest, "stickers": rows}
    pack_category = _FLAGS["pack_category"].format(pack=pack)
    exists = _page_exists(
        _COMMON["category_page_title_template"].format(
            category=pack_category
        )
    )
    return plan.build_plan(
        record,
        pack_manifest,
        matches,
        DATA,
        pack_category_exists=exists,
        extra_exceptions=extra_exceptions,
    )


def _page_exists(title):
    """True when a page record exists, even without a revision."""
    result = api_get({"action": "query", "titles": title})
    return "missing" not in result["query"]["pages"][0]


def _file_exists(name):
    """True when the file itself is on the wiki."""
    result = api_get(
        {
            "action": "query",
            "titles": _COMMON["file_page_title_template"].format(name=name),
            "prop": "imageinfo",
            "iiprop": "size",
        }
    )
    return "imageinfo" in result["query"]["pages"][0]


def stage_plan(pack):
    """Print the upload plan, writing nothing."""
    Publisher.print_plan(_build_plan(pack))
    return 0


def stage_upload(pack, apply):
    """Upload one pack, or print the plan without --apply."""
    if not _SWITCHES["upload"]:
        print("upload stage is disabled in flags/sources/stickers.yaml")
        return 1
    upload_plan = _build_plan(pack)
    wiki_writes = load_flags("sources/posts")["switches"]["wiki_writes"]
    dry = not (apply and wiki_writes)
    if dry:
        Publisher.print_plan(upload_plan)
        print("plan only: add --apply to write to the wiki")
        return 0
    publisher = Publisher(
        load_summaries(),
        plan.REQUIRED_KEYS,
        file_exists=_file_exists,
        apply_link_edit=lambda *args: None,
        page_text=live_text,
        download=lambda url, name: url,
    )
    publisher.apply_page_creates(upload_plan.page_creates)
    statuses = publisher.apply_file_uploads(upload_plan.file_uploads)
    for name, status in statuses.items():
        print(f"{status}: {name}")
    for exception in upload_plan.exceptions:
        print(f"EXCEPTION {exception}")
    publisher.purge()
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Fetch, plan, and upload sticker packs"
    )
    subparsers = parser.add_subparsers(dest="stage", required=True)
    for stage, help_text in (
        ("fetch", "download one pack from its published sources"),
        ("sheet", "rebuild the verification sheets for one pack"),
        ("plan", "print the upload plan for one pack"),
        ("upload", "upload one pack (plan only without --apply)"),
    ):
        subparser = subparsers.add_parser(stage, help=help_text)
        subparser.add_argument("pack", help="pack number, for example 18")
        if stage == "upload":
            subparser.add_argument(
                "--apply",
                action="store_true",
                help="write to the wiki (default: plan only)",
            )
    args = parser.parse_args(argv)
    if args.stage == "fetch":
        return stage_fetch(args.pack)
    if args.stage == "sheet":
        return stage_sheet(args.pack)
    if args.stage == "plan":
        return stage_plan(args.pack)
    return stage_upload(args.pack, args.apply)


if __name__ == "__main__":
    raise SystemExit(main())
