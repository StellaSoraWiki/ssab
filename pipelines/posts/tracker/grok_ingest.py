# SPDX-License-Identifier: CC0-1.0

"""Ingest one fed Grok raw dump into the tracker timeline pools.

A fed dump is a single text file in the grok-x-mcp-2026-12
format. Ingest copies it verbatim into the raw archive, polls the
grok sources through the runtime with the file as the inbox, parses
each stored block with the format parser, and merges the parsed
posts into the per-language timeline pools. Posts already in a
pool are skipped, so a post collected earlier is never re-added.
The command prints one JSON summary line and does no wiki work.

Usage: python -m pipelines.posts.tracker.grok_ingest FILE [--apply]

Without --apply the ingest reports what would be inserted and
writes nothing.
"""

import argparse
from collections import Counter
import contextlib
import datetime
import io
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile

from connectors import grok_x_mcp_2026_12 as grok_connector
from core.config import load_flags

_FLAGS = load_flags("sources/posts")
from core import registry, storage
from core.runtime import Runtime
from pipelines.posts import grok_x_mcp_2026_12 as grok_parser

SOURCE_KEYS = tuple(_FLAGS["grok_source_keys"])
_CONNECTORS = {grok_connector.FORMAT: grok_connector}
# The registry resolves every posts source at load time, including
# other connectors' settings; Grok ingest must not depend on them
_UNRELATED_ENV = tuple(_FLAGS["grok_unrelated_env"])


def _pool_name(lang):
    return _FLAGS["grok_pool_name_template"].format(lang=lang)


def _pool_post(parsed):
    """Convert one parsed record to the shared pool post format.

    The parser's classification and truncation flags ride on the
    pool post: matching skips reposts, and a truncated post
    surfaces as an exception instead of filing silently.
    """
    handle = parsed["account"].lstrip("@")
    moment = datetime.datetime.fromisoformat(parsed["timestamp"])
    images = [
        item["url"] for item in parsed["media"] if item["type"] == "photo"
    ]
    videos = [
        item["url"] for item in parsed["media"] if item["type"] == "video"
    ]
    return {
        "account": handle,
        "id": parsed["post_id"],
        "timestamp_ms": int(moment.timestamp() * 1000),
        "date_utc": moment.strftime("%Y-%m-%dT%H:%M:%SZ"),
        "text": parsed["content"],
        "images": images,
        "videos": videos,
        "url": _FLAGS["grok_post_url_template"].format(
            handle=handle, post_id=parsed["post_id"]
        ),
        "source": "grok",
        "type": parsed["type"],
        "content_truncated": parsed["content_truncated"],
    }


class _TimelineSink:
    """Runtime sink that merges parsed Grok posts into the timelines.

    The timeline pools are the sink's known IDs, so the runtime
    and connector dedupe against them; a record whose post is
    already pooled is skipped here as well, and the pool copy wins.
    """

    def __init__(self, timelines, languages):
        self._timelines = timelines
        self._languages = languages
        self._ids = {
            lang: {post["id"] for post in posts}
            for lang, posts in timelines.items()
        }
        self.new_by_lang = Counter()
        self.errors = []
        self.changed = set()

    def known_ids(self, source):
        return set(self._ids[self._languages[source]])

    def load_state(self, source):
        return {}

    def save_state(self, source, state):
        pass

    def save_records(self, records):
        for record in records:
            lang = self._languages[record.source]
            try:
                parsed = grok_parser.parse_block(record.payload["raw_text"])
            except ValueError as error:
                self.errors.append(
                    {
                        "source": record.source,
                        "post_id": str(record.external_id),
                        "error": str(error),
                    }
                )
                continue
            post = _pool_post(parsed)
            if post["id"] in self._ids[lang]:
                continue
            self._ids[lang].add(post["id"])
            self._timelines[lang].append(post)
            self.new_by_lang[lang] += 1
            self.changed.add(lang)


def _load_timelines(languages):
    timelines = {}
    for lang in languages.values():
        if lang in timelines:
            continue
        try:
            timelines[lang] = storage.load_json(_pool_name(lang))
        except FileNotFoundError:
            timelines[lang] = []
    return timelines


def _archive(source_path, dry_run):
    """Copy the fed file verbatim into the raw archive.

    Returns the archive path. An identical file already archived
    is left as is; a different file under the same name is an
    error, because archive files are never edited.
    """
    archive_dir = storage.DATA / "grok_raw"
    target = archive_dir / source_path.name
    if target.exists():
        if target.read_bytes() == source_path.read_bytes():
            return target
        raise RuntimeError(f"archive file already exists: {target}")
    if not dry_run:
        archive_dir.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source_path, target)
    return target


def ingest(source_path, *, dry_run=False):
    """Ingest one fed dump file and return the summary mapping."""
    source_path = Path(source_path)
    if not source_path.is_file():
        raise FileNotFoundError(f"fed file not found: {source_path}")
    text = source_path.read_text(encoding="utf-8")
    blocks = sum(1 for _ in grok_connector.frame_blocks(text))
    _, parse_errors = grok_parser.parse_blocks(text)
    archive_path = _archive(source_path, dry_run)

    for name in _UNRELATED_ENV:
        os.environ.setdefault(name, "")
    definitions = registry.load_sources("posts", enabled_only=True)
    languages = {
        key: definitions[key]["language"]
        for key in SOURCE_KEYS
        if key in definitions
    }
    if set(languages) != set(SOURCE_KEYS):
        missing = sorted(set(SOURCE_KEYS) - set(languages))
        raise RuntimeError(f"grok sources not registered: {', '.join(missing)}")
    timelines = _load_timelines(languages)
    sink = _TimelineSink(timelines, languages)

    with tempfile.TemporaryDirectory() as staging:
        shutil.copyfile(archive_path if archive_path.exists() else source_path,
                        Path(staging) / source_path.name)
        previous = os.environ.get(grok_connector.INBOX_ENV)
        os.environ[grok_connector.INBOX_ENV] = staging
        try:
            runtime = Runtime(_CONNECTORS, sink)
            # The runtime's progress lines are not part of the summary
            with contextlib.redirect_stdout(io.StringIO()):
                status = runtime.poll_area("posts", keys=list(SOURCE_KEYS))
        finally:
            if previous is None:
                os.environ.pop(grok_connector.INBOX_ENV, None)
            else:
                os.environ[grok_connector.INBOX_ENV] = previous
    if status:
        raise RuntimeError("grok source poll failed")

    if not dry_run:
        # Storage progress lines are not part of the summary
        with contextlib.redirect_stdout(io.StringIO()):
            for lang in sorted(sink.changed):
                merged = sorted(
                    timelines[lang], key=lambda post: post["timestamp_ms"]
                )
                storage.save_json(_pool_name(lang), merged)
    new_total = sum(sink.new_by_lang.values())
    errors = len(parse_errors) + len(sink.errors)
    return {
        "file": source_path.name,
        "archived": str(archive_path),
        "dry_run": dry_run,
        "blocks": blocks,
        "new": new_total,
        "new_by_language": {
            lang: sink.new_by_lang[lang] for lang in sorted(sink.new_by_lang)
        },
        "duplicates_skipped": blocks - new_total - errors,
        "errors": errors,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Ingest one fed Grok raw dump into the timeline pools"
    )
    parser.add_argument("file", help="path to the fed raw dump file")
    parser.add_argument(
        "--apply",
        action="store_true",
        help="archive and insert the posts (default: report only)",
    )
    args = parser.parse_args(argv)
    try:
        summary = ingest(args.file, dry_run=not args.apply)
    except (FileNotFoundError, RuntimeError) as error:
        print(json.dumps({"error": str(error)}))
        return 1
    print(json.dumps(summary, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
