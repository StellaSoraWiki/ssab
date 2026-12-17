# SPDX-License-Identifier: CC0-1.0

"""Resolve sticker character names from the generated table.

Character names are data, not operator guesswork. The table
in character_names.yaml is generated from a checkout of
the repository named in flags/sources/stickers.yaml, whose
per-locale character files map character IDs to names in each
language:

    uv run python -m pipelines.stickers.characters PATH

PATH is the checkout root. The command reads only the
character text files and rewrites character_names.yaml
next to this module. Regenerate it when new characters ship;
never edit the table by hand.

Counterpart channels that name files after characters (the
Korean folder does) resolve deterministically through the
table: a filename stem is one character name with an optional
sequence number, or several names joined with "&". Combined
with content matching to the English order, that names every
sticker in the pack without a person reading the sheet.
"""

import json
from pathlib import Path
import re
import sys

import yaml

from core.config import load_flags

_FLAGS = load_flags("sources/stickers")
TABLE_PATH = Path(__file__).parent / _FLAGS["character_table_file"]
_KEY = re.compile(_FLAGS["character_key_pattern"])


def generate_table(checkout):
    """Return the character table read from a data checkout."""
    checkout = Path(checkout)
    table = {}
    for language, relative in _FLAGS["character_data_paths"].items():
        path = checkout / relative
        if not path.exists():
            continue
        names = json.loads(path.read_text(encoding="utf-8"))
        for key, name in names.items():
            match = _KEY.match(key)
            if match and name:
                table.setdefault(int(match.group(1)), {})[
                    language
                ] = name
    return {
        character_id: table[character_id]
        for character_id in sorted(table)
    }


def write_table(checkout, table_path=TABLE_PATH):
    """Regenerate character_names.yaml from a data checkout."""
    table = generate_table(checkout)
    lines = [
        "# Generated from "
        + _FLAGS["character_data_repo_url"]
        + "; do not edit.",
        "# Regenerate: uv run python -m pipelines.stickers.characters",
        "# followed by the checkout path. See characters.py.",
        "characters:",
    ]
    for character_id, names in table.items():
        lines.append(f"  {character_id}:")
        for language in _FLAGS["character_data_paths"]:
            if language in names:
                lines.append(
                    f"    {language}: "
                    + json.dumps(names[language], ensure_ascii=False)
                )
    Path(table_path).write_text(
        "\n".join(lines) + "\n", encoding="utf-8"
    )
    return table


def load_table(table_path=TABLE_PATH):
    """Return {character_id: {language: name}} from the table."""
    with Path(table_path).open(encoding="utf-8") as stream:
        data = yaml.safe_load(stream)
    return {
        int(character_id): dict(names)
        for character_id, names in data["characters"].items()
    }


def resolve_filename(name, language, table=None):
    """Resolve one counterpart filename to character IDs.

    Returns (character_ids, sequence) where sequence is the
    trailing number in the filename, or None. Raises
    ValueError naming the unknown character when a name in
    the filename is not in the table for the language.
    """
    table = load_table() if table is None else table
    by_name = {
        names[language]: character_id
        for character_id, names in table.items()
        if language in names
    }
    stem = Path(name).stem
    sequence = None
    match = re.search(r"(\d+)$", stem)
    if match:
        sequence = int(match.group(1))
        stem = stem[:match.start()]
    character_ids = []
    for part in stem.split(_FLAGS["character_name_separator"]):
        part = part.strip()
        if part not in by_name:
            raise ValueError(
                f"{name}: unknown {language} character {part!r}"
            )
        character_ids.append(by_name[part])
    return character_ids, sequence


def derive_rows(record, matches, language=None, table=None):
    """Derive manifest sticker rows from named counterpart files.

    matches is the match result for the language whose files
    carry character names. Returns (rows, exceptions): rows
    in English pack order with English character names, or
    empty rows when any English sticker cannot be named.
    """
    table = load_table() if table is None else table
    if language is None:
        language = _FLAGS["named_counterpart_language"]
    reference = _FLAGS["reference_language"]
    en_files = record["files"].get(reference) or []
    entries = record["files"].get(language) or []
    language_matches = matches.get(language, ({}, []))[0]
    rows = []
    exceptions = []
    counts = {}
    for index in range(len(en_files)):
        match = language_matches.get(index)
        if match is None:
            exceptions.append(
                f"{language}: English sticker {index + 1} has no "
                "named counterpart to derive its character from"
            )
            continue
        filename = entries[match["index"]]["name"]
        try:
            character_ids, sequence = resolve_filename(
                filename, language, table
            )
        except ValueError as error:
            exceptions.append(str(error))
            continue
        names = [table[character_id][reference]
                 for character_id in character_ids]
        counts[names[0]] = counts.get(names[0], 0) + 1
        row = {
            "character": names[0],
            "id": sequence if sequence is not None
            else counts[names[0]],
        }
        if len(names) > 1:
            row["categories"] = names
        rows.append(row)
    if exceptions:
        return [], exceptions
    return rows, []


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if len(argv) != 1:
        print(
            "usage: python -m pipelines.stickers.characters "
            "CHARACTER_DATA_CHECKOUT",
            file=sys.stderr,
        )
        return 2
    table = write_table(argv[0])
    print(f"wrote {len(table)} characters to {TABLE_PATH}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
