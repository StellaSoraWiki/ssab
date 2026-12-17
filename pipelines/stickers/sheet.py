# SPDX-License-Identifier: CC0-1.0

"""Build labeled sticker sheets for character verification.

A sheet lays one language's stickers out in pack order with
each file name under its image, so a person can confirm which
character each sticker shows before the manifest records it.
"""

import os
from pathlib import Path

from PIL import Image, ImageDraw

from core.config import load_flags

_FLAGS = load_flags("sources/stickers")


def build_sheet(files, out, columns=None, cell=None):
    """Write one sheet image for files in the given order."""
    columns = columns or _FLAGS["sheet_columns"]
    cell = cell or _FLAGS["sheet_cell_pixels"]
    label_pixels = _FLAGS["sheet_label_pixels"]
    inset = _FLAGS["sheet_image_inset_pixels"]
    rows = (len(files) + columns - 1) // columns
    sheet = Image.new(
        "RGB",
        (columns * cell, rows * (cell + label_pixels)),
        _FLAGS["sheet_background"],
    )
    draw = ImageDraw.Draw(sheet)
    for index, path in enumerate(files):
        with Image.open(path) as opened:
            # Animated stickers show their last frame, which is
            # the settled pose a person recognizes
            opened.seek(getattr(opened, "n_frames", 1) - 1)
            image = opened.convert("RGBA")
        image.thumbnail((cell - 2 * inset, cell - 2 * inset))
        background = Image.new(
            "RGBA", image.size, _FLAGS["sheet_background"]
        )
        x = (index % columns) * cell
        y = (index // columns) * (cell + label_pixels)
        sheet.paste(
            Image.alpha_composite(background, image).convert("RGB"),
            (x + inset, y + inset),
        )
        draw.text(
            (x + _FLAGS["sheet_label_inset_pixels"], y + cell),
            os.path.basename(str(path))[
                :_FLAGS["sheet_label_max_chars"]
            ],
            fill=_FLAGS["sheet_label_color"],
        )
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    sheet.save(out)
    return out
