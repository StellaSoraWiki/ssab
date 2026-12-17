# SPDX-License-Identifier: CC0-1.0

"""Load sticker pack manifests.

A manifest is the operator-verified data for one pack: where
each language published it and, once a person has checked the
sticker sheet, which character each sticker shows. Code never
guesses either half. A pack without a confirmed character list
fetches and sheets normally, but its upload plan reports the
missing mapping instead of inventing names.

Manifest files live in the manifest directory named in
flags/sources/stickers.yaml, next to this module, one YAML
file per pack:

    pack: "18"
    title: Daily Life in Monoliths
    sources:
      EN: {drive_file_id: "..."}
      JP: {fankit_pack: 23}
      KR: {drive_folder_id: "..."}
    stickers:
      - {character: Kaede, id: 1}
      - {character: Chaton, id: 4, categories: [Chaton, Kasimira]}

The stickers list is in English pack order, one row per English
sticker. The optional categories list names every character
category the file belongs to when a sticker shows more than
the named character.
"""

from pathlib import Path

import yaml

from core.config import load_flags

_FLAGS = load_flags("sources/stickers")
PACKS_DIR = Path(__file__).parent / _FLAGS["manifest_dir"]


def load_manifest(pack, packs_dir=PACKS_DIR):
    """Return the manifest mapping for one pack, or raise."""
    pack = str(pack)
    for path in sorted(Path(packs_dir).glob(_FLAGS["manifest_glob"])):
        with path.open(encoding="utf-8") as stream:
            manifest = yaml.safe_load(stream)
        if isinstance(manifest, dict) and str(
            manifest.get("pack")
        ) == pack:
            return validate_manifest(manifest, path.name)
    raise RuntimeError(f"no sticker pack manifest for pack {pack}")


def validate_manifest(manifest, name="manifest"):
    """Check one manifest mapping and return it normalized."""
    if not isinstance(manifest, dict):
        raise ValueError(f"{name}: manifest must be a mapping")
    if not str(manifest.get("pack") or ""):
        raise ValueError(f"{name}: pack is required")
    manifest = dict(manifest)
    manifest["pack"] = str(manifest["pack"])
    manifest.setdefault("title", "")
    sources = manifest.get("sources") or {}
    if not isinstance(sources, dict) or not all(
        isinstance(locator, dict) for locator in sources.values()
    ):
        raise ValueError(f"{name}: sources must map language to locator")
    manifest["sources"] = {
        str(language).upper(): dict(locator)
        for language, locator in sources.items()
    }
    stickers = manifest.get("stickers") or []
    if not isinstance(stickers, list):
        raise ValueError(f"{name}: stickers must be a list")
    for row in stickers:
        if not isinstance(row, dict) or not row.get("character"):
            raise ValueError(
                f"{name}: each sticker row needs a character"
            )
        if not isinstance(row.get("id"), int):
            raise ValueError(f"{name}: each sticker row needs an id")
        categories = row.get("categories")
        if categories is not None and not (
            isinstance(categories, list)
            and all(isinstance(item, str) and item for item in categories)
        ):
            raise ValueError(
                f"{name}: categories must list character names"
            )
    manifest["stickers"] = stickers
    return manifest
