# SPDX-License-Identifier: CC0-1.0

"""Fetch one sticker pack from its published sources.

Fetching is deterministic: the manifest names each language's
locator, the source registry names the channel, and an adapter
per channel kind downloads the bytes. This module unpacks
archives, writes the sticker images under the data directory,
records the pack in the database, and builds a labeled sheet
per language for character verification. It never writes to
the wiki.

An adapter is called as adapter(definition, locator) and
returns one of:

    {"archive": {"name": ..., "data": bytes}}
    {"files": [{"name": ..., "data": bytes}, ...]}

A language with no declared channel or no manifest locator is
reported as an exception, never fetched by guessing.
"""

import hashlib
from pathlib import Path
import re

import libarchive

from core.config import load_flags
from core.storage import DATA
from pipelines.stickers import sheet, store

_FLAGS = load_flags("sources/stickers")
_IMAGE_SUFFIXES = frozenset(_FLAGS["image_suffixes"])
_ARCHIVE_SUFFIXES = (
    (b"Rar!", ".rar"),
    (b"PK\x03\x04", ".zip"),
    (b"7z\xbc\xaf\x27\x1c", ".7z"),
    (b"\x1f\x8b", ".tar.gz"),
)


def _natural_key(name):
    """Sort key that orders embedded numbers by value."""
    return [
        int(part) if part.isdigit() else part
        for part in re.split(r"(\d+)", name)
    ]


def _archive_suffix(data, fallback_name):
    """Name an archive by its content, not its claimed name."""
    for magic, suffix in _ARCHIVE_SUFFIXES:
        if data.startswith(magic):
            return suffix
    suffix = Path(fallback_name).suffix
    return suffix or _FLAGS["archive_fallback_suffix"]


def unpack_archive(data):
    """Return [{name, data}] image entries from one archive.

    Entry names keep only their final component, so a hostile
    or nested archive cannot write outside the pack directory.
    Non-image entries are dropped and reported by the caller
    through the names it does not see; an archive libarchive
    cannot read raises instead of returning partial content.
    """
    entries = []
    try:
        with libarchive.memory_reader(data) as archive:
            for entry in archive:
                if not entry.isfile:
                    continue
                name = Path(entry.pathname).name
                if Path(name).suffix.lower() not in _IMAGE_SUFFIXES:
                    continue
                entries.append(
                    {"name": name, "data": b"".join(entry.get_blocks())}
                )
    except Exception as exc:
        raise RuntimeError(f"could not unpack archive: {exc}") from exc
    if not entries:
        raise RuntimeError("archive holds no sticker images")
    entries.sort(key=lambda item: _natural_key(item["name"]))
    return entries


def _write(data_dir, relative, data):
    path = data_dir / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return {
        "name": path.name,
        "path": relative.as_posix(),
        "sha256": hashlib.sha256(data).hexdigest(),
        "size": len(data),
    }


def fetch_pack(manifest, sources, adapters, data_dir=None):
    """Fetch every language of one pack and record the result.

    sources maps language to its registry definition and
    adapters maps channel kind to its download callable.
    Returns a report with per-language file rows, sheet paths,
    and exceptions for languages that could not be fetched.
    """
    data_dir = DATA if data_dir is None else Path(data_dir)
    pack = str(manifest["pack"])
    reference = _FLAGS["reference_language"]
    languages = [reference] + [
        language
        for language in _FLAGS["counterpart_languages"]
        if language != reference
    ]
    files = {}
    archives = {}
    sheets = {}
    exceptions = []
    for language in languages:
        definition = sources.get(language)
        locator = manifest["sources"].get(language)
        if definition is None:
            exceptions.append(
                f"{language}: no sticker source channel is declared"
            )
            continue
        if locator is None:
            exceptions.append(
                f"{language}: manifest names no source locator"
            )
            continue
        adapter = adapters.get(definition["kind"])
        if adapter is None:
            exceptions.append(
                f"{language}: no adapter for kind "
                f"{definition['kind']}"
            )
            continue
        try:
            result = adapter(definition, locator)
            archives[language] = None
            if "archive" in result:
                archive = result["archive"]
                suffix = _archive_suffix(
                    archive["data"], archive.get("name", "")
                )
                relative = Path(_FLAGS["raw_archive_dir"]) / _FLAGS[
                    "raw_archive_name"
                ].format(
                    pack=pack, language=language.lower(), suffix=suffix
                )
                archives[language] = _write(
                    data_dir, relative, archive["data"]
                )
                entries = unpack_archive(archive["data"])
            else:
                entries = sorted(
                    result["files"],
                    key=lambda item: _natural_key(item["name"]),
                )
                entries = [
                    entry
                    for entry in entries
                    if Path(entry["name"]).suffix.lower()
                    in _IMAGE_SUFFIXES
                ]
                if not entries:
                    raise RuntimeError("source holds no sticker images")
        except RuntimeError as exc:
            exceptions.append(f"{language}: {exc}")
            continue
        rows = []
        for entry in entries:
            relative = (
                Path(_FLAGS["pack_files_dir"])
                / _FLAGS["pack_dir_name"].format(pack=pack)
                / language.lower()
                / Path(entry["name"]).name
            )
            row = _write(data_dir, relative, entry["data"])
            row["source_name"] = entry["name"]
            rows.append(row)
        files[language] = rows
        sheet_path = (
            data_dir
            / _FLAGS["sheet_dir"]
            / _FLAGS["sheet_name"].format(
                pack=pack, language=language.lower()
            )
        )
        sheet.build_sheet(
            [data_dir / row["path"] for row in rows], sheet_path
        )
        sheets[language] = sheet_path
    if files:
        store.save_pack(manifest, files, archives, data_dir=data_dir)
    return {
        "pack": pack,
        "files": files,
        "archives": archives,
        "sheets": sheets,
        "exceptions": exceptions,
    }
