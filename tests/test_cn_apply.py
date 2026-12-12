# SPDX-License-Identifier: CC0-1.0

"""Offline dry-run smoke test for the CN apply step.

The apply step builds its plan from fixture chain files and runs
against a fake live wiki. In dry-run mode the planned upload must
pass the (stubbed) signature identity check and report as a
would-upload, and the table link fill as a would-edit.
"""

from contextlib import ExitStack
from pathlib import Path
import tempfile
import unittest
from unittest import mock

from pipelines.posts.cn import cn_step5_apply as apply

_MEDIA = Path(tempfile.mkdtemp()) / "cn1.png"
_MEDIA.write_bytes(b"cn image bytes")

ROW = {
    "row_id": "Nova Manga#1",
    "page": "Social Media Posts",
    "series": "Nova Manga",
    "title": "Story One",
    "preview_file": "Story One EN.png",
    "status": "matched",
    "cn": {
        "post_id": "12345",
        "url": "https://www.bilibili.com/opus/12345",
        "images": ["https://example.invalid/cn1.png"],
        "image_index": 0,
        "timestamp_ms": 1000,
    },
    "table_cn_link": None,
}
PAGE_TEXT = "\n".join(
    [
        "intro",
        "|",
        "[https://example.invalid/en EN]",
        "[[File:Story One EN.png|thumb]]",
    ]
)
TEXTS = {
    "File:Story One EN.png": (
        "{{Sticker}}\n\n== Summary ==\nRetrieved from x\n"
        "[[Category:English images]]\n[[Category:Nova Manga images]]"
    ),
    "Social Media Posts": PAGE_TEXT,
}
SUMMARIES = {key: "summary" for key in apply.REQUIRED_KEYS}


def _load_json(name):
    if name == "cn_apply_state.json":
        raise FileNotFoundError(name)
    return {
        "cn_match.json": {"rows": [ROW]},
        "cn_posts_bilibili.json": {"CN": []},
        "smp_plan.json": {
            "en_page_edits": [
                {"row_id": "Nova Manga#1", "file": "Story One EN.png"}
            ],
            "moves": [],
            "uploads": [],
        },
        "odyssey_plan.json": {"en_page_edits": [], "uploads": []},
        "tracker_report.json": {"processed": []},
    }[name]


def extra_patches(module):
    return [
        mock.patch.object(module, "save_json", lambda name, obj: name),
        mock.patch.object(
            module,
            "live_texts",
            lambda titles: {t: TEXTS.get(t) for t in titles},
        ),
        mock.patch.object(module, "media_path", lambda url: str(_MEDIA)),
        mock.patch.object(
            module,
            "identity_ok",
            lambda path, post_id, image_index, timestamp_ms: True,
        ),
    ]


class CnApplyDryRunTest(unittest.TestCase):
    def test_dry_run_upload_and_table_fill(self):
        lines = []
        with ExitStack() as stack:
            for patcher in (
                mock.patch.object(apply, "DRY", True),
                mock.patch.object(
                    apply, "load_summaries", lambda: SUMMARIES
                ),
                mock.patch.object(apply, "load_json", _load_json),
                mock.patch.object(
                    apply, "live_text", lambda title: TEXTS.get(title)
                ),
                mock.patch.object(apply, "log", lines.append),
                *extra_patches(apply),
            ):
                stack.enter_context(patcher)
            code = apply.main([])
        self.assertEqual(code, 0)
        for expected in (
            "plan built: 1 uploads, 1 page edits, 0 notes -> cn_plan.json",
            "DRY would upload Story One CN.png (14 bytes, identity ok)",
            "DRY would smp-fill Nova Manga#1",
            "uploads: {'would-upload': 1}",
            "edits: {'would-edit': 1}",
            "problems: 0",
        ):
            self.assertIn(expected, lines)


if __name__ == "__main__":
    unittest.main()
