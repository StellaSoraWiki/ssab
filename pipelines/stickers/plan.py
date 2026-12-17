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
REQUIRED_KEYS = ("file_upload", "category_create_pack")


def _title(pack, language, row, index, extension):
    if row is not None:
        return (
            f"Sticker {language} Pack {pack} "
            f"{row['character']} {row['id']}.{extension}"
        )
    return f"Sticker {language} Pack {pack} {index + 1}.{extension}"


def _text(language, pack_category, row, parent_title):
    if parent_title is None:
        template = "{{Sticker}}"
    else:
        template = f"{{{{Sticker|parent=File:{parent_title}}}}}"
    lines = [
        template,
        f"[[Category:{_FLAGS['category']}]]",
        f"[[Category:{_FLAGS['language_categories'][language]}]]",
        f"[[Category:{pack_category}]]",
    ]
    if row is not None:
        categories = row.get("categories") or [row["character"]]
        lines.extend(
            f"[[Category:{character} images]]"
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
    en_files = record["files"].get("EN") or []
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
        page_creates.append(
            PageCreateItem(
                title=f"Category:{pack_category}",
                text=(
                    f"{{{{Catnav|{category}}}}}\n"
                    f"[[Category:{category}]]"
                ),
                summary_key="category_create_pack",
                tag=f"create Category:{pack_category}",
            )
        )
    uploads = []
    en_titles = []
    for index, entry in enumerate(en_files):
        row = rows[index] if verified else None
        extension = Path(entry["name"]).suffix.lstrip(".").lower()
        title = _title(pack, "EN", row, index, extension)
        en_titles.append(title)
        uploads.append(
            FileUploadItem(
                file=title,
                source_url=str(data_dir / entry["path"]),
                text=_text("EN", pack_category, row, None),
                summary_key="file_upload",
                exists_summary_key="file_upload",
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
                    summary_key="file_upload",
                    exists_summary_key="file_upload",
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
