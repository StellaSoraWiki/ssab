# SPDX-License-Identifier: CC0-1.0

"""Offline dry-run smoke test for the SMP apply step.

The apply step runs against fixture plan files and a fake live
wiki. In dry-run mode it must classify every item exactly as the
pre-publisher code did: already-done items skipped, actionable
items reported as would-move / would-edit / would-upload, and an
unexpected live state reported as a problem.
"""

import unittest
from unittest import mock

from pipelines.posts.smp import smp_step5_apply as apply

SERIES = apply.SERIES_ORDER[0]
PAGE_TEXT = "\n".join(
    [
        "intro",
        "|",
        "[https://example.invalid/old EN]",
        "[[File:Prev A EN.png|thumb]]",
    ]
)

PLAN = {
    "moves": [
        {"row_id": "r1", "from": "Old A EN.png", "to": "New A EN.png"},
        {"row_id": "r1", "from": "Old B EN.png", "to": "New B EN.png"},
    ],
    "en_page_edits": [
        {
            "row_id": "r1",
            "file": "New B EN.png",
            "current_text": "cur",
            "planned_text": "plan",
            "summary_key": "post_add_template_and_source",
        }
    ],
    "standardize": [
        {
            "row_id": "r1",
            "file": "Std JP.png",
            "current_text": "cur2",
            "planned_text": "plan2",
            "summary_key": "file_add_categories",
        }
    ],
    "uploads": [
        {
            "row_id": "r1",
            "file": "Up KR.png",
            "source_media": "https://example.invalid/kr.png",
            "planned_text": "uptext",
        },
        {
            "row_id": "r1",
            "file": "Done KR.png",
            "source_media": "https://example.invalid/d.png",
            "planned_text": "donetext",
        },
        {
            "row_id": "r1",
            "file": "Bad KR.png",
            "source_media": "https://example.invalid/b.png",
            "planned_text": "badtext",
        },
    ],
    "page_link_fills": [
        {"row_id": "r1", "add": {"JP": "[https://example.invalid/jp JP]"}}
    ],
    "page_link_fixes": [
        {
            "row_id": "r1",
            "fix": {
                "EN": {
                    "from_url": "https://example.invalid/old",
                    "to_url": "https://example.invalid/new",
                }
            },
        }
    ],
}
MATCH = {"rows": [{"row_id": "r1", "series": SERIES}]}
ROWS = [{"row_id": "r1", "preview_file": "Prev A EN.png"}]
TEXTS = {
    "File:Old A EN.png": "#REDIRECT [[File:New A EN.png]]",
    "File:New A EN.png": "plan",
    "File:Old B EN.png": "cur",
    "File:Std JP.png": "cur2",
    "File:Done KR.png": "donetext",
    "File:Bad KR.png": "weird",
    "Social Media Posts": PAGE_TEXT,
}
SUMMARIES = {key: "summary" for key in apply.REQUIRED_KEYS}


def _load_json(name):
    return {
        "smp_plan.json": PLAN,
        "smp_match.json": MATCH,
        "smp_rows.json": ROWS,
    }[name]


class SmpApplyDryRunTest(unittest.TestCase):
    def test_dry_run_classifies_every_section(self):
        lines = []
        with (
            mock.patch.object(apply, "DRY", True),
            mock.patch.object(apply, "load_summaries", lambda: SUMMARIES),
            mock.patch.object(apply, "load_json", _load_json),
            mock.patch.object(
                apply, "live_text", lambda title: TEXTS.get(title)
            ),
            mock.patch.object(apply, "log", lines.append),
        ):
            code = apply.main([])
        self.assertEqual(code, 2)
        for expected in (
            "SKIP already-moved move Old A EN.png -> New A EN.png",
            "DRY would move Old B EN.png -> New B EN.png",
            "DRY would edit en-edit New B EN.png",
            "DRY would edit standardize Std JP.png",
            "DRY would upload Up KR.png <- https://example.invalid/kr.png",
            "SKIP already-done upload Done KR.png",
            "DRY would link-fix r1",
            "DRY would link-fill r1",
            "moves: {'already': 1, 'would-move': 1}",
            "en_edits: {'would-edit': 1}",
            "standardized: {'would-edit': 1}",
            "uploads: {'would-upload': 1, 'already': 1}",
            "fills: {'would-edit': 1}",
            "fixes: {'would-edit': 1}",
            "problems: 1",
        ):
            self.assertIn(expected, lines)
        problems = [line for line in lines if "Bad KR.png" in line]
        self.assertEqual(len(problems), 2)  # inline and in the summary
        self.assertIn("file exists with unexpected text", problems[0])


if __name__ == "__main__":
    unittest.main()
