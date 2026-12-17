# SPDX-License-Identifier: CC0-1.0

"""Sticker filename parsing and language categories."""

import re

from core.config import load_flags

_FLAGS = load_flags("sources/stickers")
LANG = _FLAGS["language_categories"]


NAME1 = re.compile(_FLAGS["legacy_name_pattern"], re.I)
NAME2 = re.compile(_FLAGS["legacy_name_id_pattern"], re.I)
NAME_OLD1 = re.compile(
    _FLAGS["legacy_name_meowber_pattern"], re.I
)
NAME_OLD2 = re.compile(
    _FLAGS["legacy_name_daily_safety_pattern"], re.I
)


def parse_name(name):
    """Return dict(region, pack, character, id, ext) or None."""
    m = re.match(
        _FLAGS["legacy_name_daily_safety_pack_pattern"],
        name,
        re.I,
    )
    if m:
        return {
            "region": m.group(1).upper(),
            "pack": "Daily Safety Edition",
            "character": None,
            "id": m.group(3),
            "ext": m.group(4),
        }
    m = NAME1.match(name)
    if m:
        region, pack, char = m.group(1).upper(), m.group(2), m.group(3)
        if char == _FLAGS["legacy_special_edition_name"]:
            pack, char = pack + " " + _FLAGS[
                "legacy_special_edition_name"
            ], None
        return {
            "region": region,
            "pack": pack,
            "character": char,
            "id": m.group(4),
            "ext": m.group(5),
        }
    m = NAME2.match(name)
    if m:
        return {
            "region": region,
            "pack": m.group(2),
            "character": None,
            "id": m.group(3),
            "ext": m.group(4),
        }
    return None


def rename_target(name):
    """New name for the two pre-rename forms, else None."""
    m = NAME_OLD1.match(name) or NAME_OLD2.match(name)
    if not m:
        return None
    return f"Sticker {m.group(1).upper()} Pack {m.group(2)} {m.group(3)}.{m.group(4)}"
