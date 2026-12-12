# SPDX-License-Identifier: CC0-1.0

"""Offline dry-run smoke test for the Odyssey apply step.

The apply step runs against fixture plan files and a fake live
wiki. The fixture leaves episode 8 mid-flight, so verification
reports its files; every apply section must classify its items
exactly as the pre-publisher code did.
"""

import unittest
from unittest import mock

from pipelines.posts.odyssey import step5_apply as apply

PLAN = {
    "moves": [
        {"from": "Old Ep17 EN.png", "to": "Ep17 EN.png"},
        {"from": "Old Ep8 EN.png", "to": "Ep8 EN.png"},
    ],
    "en_page_edits": [
        {
            "episode": "17",
            "file": "Ep17 EN.png",
            "current_text": "cur17",
            "planned_text": "plan17",
            "summary_key": "post_add_template_and_source",
        },
        {
            "episode": "8",
            "file": "Ep8 EN.png",
            "current_text": "cur8",
            "planned_text": "plan8",
            "summary_key": "post_add_template_and_source",
        },
    ],
    "uploads": [
        {
            "episode": "17",
            "lang": "JP",
            "file": "Ep17 JP.png",
            "source_post": "https://example.invalid/jp17",
            "source_image": "https://example.invalid/jp17.png",
            "already_exists": True,
        },
        {
            "episode": "8",
            "lang": "KR",
            "file": "Ep8 KR.png",
            "source_post": "https://example.invalid/kr8",
            "source_image": "https://example.invalid/kr8.png",
            "already_exists": False,
        },
    ],
    "page_link_fills": [
        {
            "episode": "17",
            "add": {
                "JP": "[https://example.invalid/jp17 JP]",
                "KR": "[https://example.invalid/kr17 KR]",
            },
        }
    ],
}
ROWS = [
    {
        "episode": "17",
        "preview_file": "Ep17 EN.png",
        "links": {"EN": "https://example.invalid/en17"},
    },
    {
        "episode": "16",
        "preview_file": "Ep16 EN.png",
        "links": {"EN": "https://example.invalid/en16"},
    },
]
MATCH = [
    {
        "episode": "17",
        "en": {"post_url": "https://x.com/StellaSoraEN/status/3001"},
        "jp": {"post_url": "https://x.com/StellaSoraJP/status/3002"},
        "kr": {"post_url": "https://x.com/StellaSoraKR/status/3003"},
    },
    {
        "episode": "16",
        "en": {
            "post_url": "https://x.com/StellaSoraEN/status/"
            "2114280806634176719"
        },
        "jp": {"post_url": "https://x.com/StellaSoraJP/status/4002"},
        "kr": {"post_url": "https://x.com/StellaSoraKR/status/4003"},
    },
]
PAGE_TEXT = "\n".join(
    [
        "header",
        "|[https://example.invalid/en17]",
        "[[File:Ep17 EN.png|thumb]]",
        "|[https://x.com/StellaSoraEN/status/2114280806634176719 EN]",
        "[[File:Ep16 EN.png|thumb]]",
        "status/3001 status/3002 status/3003 status/4002 status/4003 "
        "status/2106670671246074186",
    ]
)
_EN_FINALS, _UPLOAD_FINALS = apply.build_finals(PLAN)
TEXTS = {
    "File:Old Ep17 EN.png": "#REDIRECT [[File:Ep17 EN.png]]",
    "File:Ep17 EN.png": _EN_FINALS["17"]["final"],
    "File:Old Ep8 EN.png": "cur8",
    "File:Ep17 JP.png": _UPLOAD_FINALS["Ep17 JP.png"]["final"],
    "Stella Odyssey": PAGE_TEXT,
}
SUMMARIES = {key: "summary" for key in apply.REQUIRED_KEYS}


def _load_json(name):
    return {
        "odyssey_plan.json": PLAN,
        "odyssey_rows.json": ROWS,
        "odyssey_match.json": MATCH,
    }[name]


class OdysseyApplyDryRunTest(unittest.TestCase):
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
        self.assertEqual(code, 2)  # episode 8 fails verification, as designed
        for expected in (
            "DRY already-moved move Old Ep17 EN.png -> Ep17 EN.png",
            "DRY would move Old Ep8 EN.png -> Ep8 EN.png",
            "SKIP already-done en-edit ep17 Ep17 EN.png",
            "DRY would edited en-edit ep8 Ep8 EN.png",
            "SKIP already-done standardize Ep17 JP.png",
            "DRY would upload Ep8 KR.png <- https://example.invalid/kr8.png",
            "DRY would link-fill ep17",
            "SKIP already-done ep16-link-fix",
            "verify counts: EN files ok 1/18, redirects ok 1/10, "
            "JP/KR files ok 1/36, page rows with EN/JP/KR 2/18",
        ):
            self.assertIn(expected, lines)


if __name__ == "__main__":
    unittest.main()
