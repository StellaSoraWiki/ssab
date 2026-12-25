#!/usr/bin/env python3
# SPDX-License-Identifier: CC0-1.0

"""Add the Trekker's Monthly section to Social Media Posts.

The tracker files Trekker's Monthly rows into a section of that
name, which the page does not have yet. This one-shot appends the
section with the standard table header and a stub row, which the
tracker fills in place with the first backfilled issue. Dry run
by default; pass --apply to write through the publisher.
"""

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.config import load_flags
from core.contracts import PageEditItem
from core.publisher import Publisher, SummaryError
from core.wiki import live_text, load_summaries
from core import wikitext

_FLAGS = load_flags("sources/posts")
SUMMARY_KEY = "page_add_section"
SECTION = "Trekker's Monthly"
STUB = (
    f"== {SECTION} ==\n"
    "\n"
    '{| class="wikitable"\n'
    "|-\n"
    "! Issue !! English Description (X) !! Links !! Preview\n"
    "|-\n"
    "| TODO\n"
    "| TODO\n"
    "| TODO\n"
    "| TODO\n"
    "|}\n"
)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()

    page = _FLAGS["smp_page"]
    base = live_text(page)
    if wikitext.section_span(base, SECTION) is not None:
        print(f"{SECTION} section already exists on {page}")
        return 0
    marker = "\n[[Category:"
    idx = base.rfind(marker)
    if idx < 0:
        print(f"STOP: no category block found on {page}")
        return 1
    new_text = base[: idx + 1] + "\n" + STUB + base[idx + 1 :]
    print(f"would append to {page} before the category block:\n")
    print(STUB)
    if not args.apply:
        print("dry run, nothing written")
        return 0
    try:
        publisher = Publisher(
            load_summaries(),
            (SUMMARY_KEY,),
            file_exists=lambda name: False,
            apply_link_edit=lambda *a: None,
        )
    except SummaryError as e:
        print(f"STOP: {e}")
        return 1
    edit = PageEditItem(
        title=page,
        text=new_text,
        base_text=base,
        summary_key=SUMMARY_KEY,
        summary_args=(("name", SECTION),),
        tag=f"add {SECTION} section to {page}",
    )
    (ok,) = publisher.apply_page_edits([edit])
    print(f"apply: {'edited' if ok else 'FAILED'}")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
