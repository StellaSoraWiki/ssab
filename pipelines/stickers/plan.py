# SPDX-License-Identifier: CC0-1.0

"""Build the upload plan for one fetched sticker pack.

Every planned file is born compliant: the sticker template
plus the Stickers, language, pack, and character categories,
uploaded in source-native format under the standard name.
Counterpart files plan only when matching tied them to an
English sticker; the template stays plain while the derived
parent name is right and gains an explicit parent only when
the counterpart extension differs from the English file's.

Character names come from the manifest alone. While the
manifest character list is missing or incomplete, titles fall
back to the ID-only form and the plan carries an exception, so
an unverified pack can be reviewed but never silently named.
"""

from pathlib import Path

from core.config import load_flags
from core.contracts import FileUploadItem, PageCreateItem, Plan

_FLAGS = load_flags("sources/stickers")
_COMMON = load_flags("core/common")
REQUIRED_KEYS = (
    _FLAGS["upload_summary_key"],
    _FLAGS["category_create_summary_key"],
)


def _title(pack, language, row, index, extension):
    if row is not None:
        return _FLAGS["title_template"].format(
            language=language,
            pack=pack,
            character=row["character"],
            id=row["id"],
            extension=extension,
        )
    return _FLAGS["title_id_template"].format(
        language=language,
        pack=pack,
        id=index + 1,
        extension=extension,
    )


def _text(language, pack_category, row, parent_title):
    if parent_title is None:
        template = _FLAGS["sticker_template"].format()
    else:
        template = _FLAGS["sticker_parent_template"].format(
            parent=parent_title
        )
    link = _COMMON["category_link_template"]
    lines = [
        template,
        link.format(category=_FLAGS["category"]),
        link.format(category=_FLAGS["language_categories"][language]),
        link.format(category=pack_category),
    ]
    if row is not None:
        categories = row.get("categories") or [row["character"]]
        lines.extend(
            link.format(
                category=_FLAGS["character_category_template"].format(
                    character=character
                )
            )
            for character in categories
        )
    return "\n".join(lines)


def build_plan(record, manifest, matches, data_dir,
               pack_category_exists=False, extra_exceptions=()):
    """Return the publisher Plan for one fetched pack.

    record is the store fetch record, matches maps language to
    the match_counterparts result for that language, and
    pack_category_exists says whether the pack category page
    is already on the wiki.
    """
    pack = str(manifest["pack"])
    data_dir = Path(data_dir)
    en_files = record["files"].get(_FLAGS["reference_language"]) or []
    if not en_files:
        return Plan(
            exceptions=(f"pack {pack}: no English files fetched",)
        )
    rows = manifest.get("stickers") or []
    verified = len(rows) == len(en_files)
    exceptions = list(extra_exceptions)
    notes = []
    if not verified:
        exceptions.append(
            f"pack {pack}: character mapping not verified "
            f"({len(rows)} of {len(en_files)} stickers named); "
            "titles use the ID-only form"
        )
    pack_category = _FLAGS["pack_category"].format(pack=pack)
    page_creates = []
    if not pack_category_exists:
        category = _FLAGS["category"]
        title = _COMMON["category_page_title_template"].format(
            category=pack_category
        )
        page_creates.append(
            PageCreateItem(
                title=title,
                text=_FLAGS["category_page_text_template"].format(
                    category=category
                ),
                summary_key=_FLAGS["category_create_summary_key"],
                tag=f"create {title}",
            )
        )
    uploads = []
    en_titles = []
    for index, entry in enumerate(en_files):
        row = rows[index] if verified else None
        extension = Path(entry["name"]).suffix.lstrip(".").lower()
        title = _title(pack, _FLAGS["reference_language"], row, index, extension)
        en_titles.append(title)
        uploads.append(
            FileUploadItem(
                file=title,
                source_url=str(data_dir / entry["path"]),
                text=_text(_FLAGS["reference_language"], pack_category, row, None),
                summary_key=_FLAGS["upload_summary_key"],
                exists_summary_key=_FLAGS["upload_summary_key"],
            )
        )
    for language in _FLAGS["counterpart_languages"]:
        entries = record["files"].get(language)
        if not entries:
            exceptions.append(
                f"{language}: no files fetched for pack {pack}"
            )
            continue
        language_matches, match_exceptions = matches.get(
            language, ({}, [])
        )
        exceptions.extend(
            f"{language}: {item}" for item in match_exceptions
        )
        matched = 0
        worst = 0
        silhouette = []
        for index, entry in enumerate(en_files):
            match = language_matches.get(index)
            if match is None:
                exceptions.append(
                    f"{language}: no counterpart matched English "
                    f"sticker {index + 1} ({entry['name']})"
                )
                continue
            matched += 1
            if match.get("method") == "silhouette":
                silhouette.append(match)
            else:
                worst = max(worst, match["distance"])
            counterpart = entries[match["index"]]
            row = rows[index] if verified else None
            extension = (
                Path(counterpart["name"]).suffix.lstrip(".").lower()
            )
            title = _title(pack, language, row, index, extension)
            en_extension = (
                Path(entry["name"]).suffix.lstrip(".").lower()
            )
            parent = (
                en_titles[index] if extension != en_extension else None
            )
            uploads.append(
                FileUploadItem(
                    file=title,
                    source_url=str(data_dir / counterpart["path"]),
                    text=_text(language, pack_category, row, parent),
                    summary_key=_FLAGS["upload_summary_key"],
                    exists_summary_key=_FLAGS["upload_summary_key"],
                )
            )
        note = (
            f"{language}: matched {matched}/{len(en_files)} "
            f"(worst distance {worst})"
        )
        if silhouette:
            note += (
                f"; {len(silhouette)} by silhouette "
                f"(lowest score "
                f"{min(m['score'] for m in silhouette):.3f}, "
                f"lowest IoU "
                f"{min(m['iou'] for m in silhouette):.3f}, "
                f"thinnest margin "
                f"{min(m['margin'] for m in silhouette):.3f})"
            )
        notes.append(note)
    return Plan(
        file_uploads=tuple(uploads),
        page_creates=tuple(page_creates),
        exceptions=tuple(exceptions),
        notes=tuple(notes),
    )
