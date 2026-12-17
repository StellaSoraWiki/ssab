# SPDX-License-Identifier: CC0-1.0

"""Sticker counterpart matching and upload plan tests."""

from pathlib import Path
import tempfile
import unittest

from pipelines.stickers import match, plan


def _scorer(distances):
    """Fake scorer: distances maps counterpart name to EN scores."""
    return lambda path, en_files: distances[Path(path).name]


class MatchCounterpartsTest(unittest.TestCase):
    def test_offset_numbering_matches_by_content(self):
        matches, exceptions = match.match_counterparts(
            ["01.png", "02.png"],
            ["02.png", "03.png"],
            scorer=_scorer(
                {"02.png": [1, 90], "03.png": [80, 2]}
            ),
        )
        self.assertEqual(exceptions, [])
        self.assertEqual(matches[0], {"index": 0, "distance": 1, "method": "hash"})
        self.assertEqual(matches[1], {"index": 1, "distance": 2, "method": "hash"})

    def test_far_ambiguous_and_claimed_become_exceptions(self):
        matches, exceptions = match.match_counterparts(
            ["01.png", "02.png"],
            ["far.png", "amb.png", "close.png", "closer.png"],
            scorer=_scorer(
                {
                    "far.png": [90, 95],
                    "amb.png": [5, 6],
                    "close.png": [4, 90],
                    "closer.png": [1, 90],
                }
            ),
        )
        self.assertEqual(matches, {0: {"index": 3, "distance": 1, "method": "hash"}})
        self.assertEqual(len(exceptions), 3)


def _record():
    return {
        "pack": "99",
        "files": {
            "EN": [
                {"name": "01.png", "path": "sticker_packs/pack99/en/01.png"},
                {"name": "02.png", "path": "sticker_packs/pack99/en/02.png"},
            ],
            "JP": [
                {"name": "02.gif", "path": "sticker_packs/pack99/jp/02.gif"},
                {"name": "03.png", "path": "sticker_packs/pack99/jp/03.png"},
            ],
        },
        "archives": {},
    }


_MANIFEST = {
    "pack": "99",
    "title": "Example",
    "sources": {},
    "stickers": [
        {"character": "Kaede", "id": 1},
        {
            "character": "Chaton",
            "id": 4,
            "categories": ["Chaton", "Kasimira"],
        },
    ],
}
_MATCHES = {
    "JP": (
        {0: {"index": 0, "distance": 3}, 1: {"index": 1, "distance": 1}},
        [],
    )
}


class BuildPlanTest(unittest.TestCase):
    def test_verified_pack_plans_named_files(self):
        with tempfile.TemporaryDirectory() as directory:
            result = plan.build_plan(
                _record(), _MANIFEST, _MATCHES, Path(directory)
            )
        titles = [item.file for item in result.file_uploads]
        self.assertEqual(
            titles,
            [
                "Sticker EN Pack 99 Kaede 1.png",
                "Sticker EN Pack 99 Chaton 4.png",
                "Sticker JP Pack 99 Kaede 1.gif",
                "Sticker JP Pack 99 Chaton 4.png",
            ],
        )
        by_title = {item.file: item for item in result.file_uploads}
        # The JP gif extension differs from its EN png, so the
        # template names the parent explicitly
        self.assertIn(
            "{{Sticker|parent=File:Sticker EN Pack 99 Kaede 1.png}}",
            by_title["Sticker JP Pack 99 Kaede 1.gif"].text,
        )
        self.assertIn(
            "[[Category:Kasimira images]]",
            by_title["Sticker EN Pack 99 Chaton 4.png"].text,
        )
        self.assertIn(
            "[[Category:Japanese stickers]]",
            by_title["Sticker JP Pack 99 Chaton 4.png"].text,
        )
        self.assertEqual(
            [item.title for item in result.page_creates],
            ["Category:Pack 99 stickers"],
        )
        # KR and CN were not fetched, so both report
        self.assertTrue(
            any(item.startswith("KR:") for item in result.exceptions)
        )
        self.assertTrue(
            any(item.startswith("CN:") for item in result.exceptions)
        )
        self.assertTrue(
            all(
                item.summary_key == "file_upload"
                for item in result.file_uploads
            )
        )

    def test_unverified_mapping_falls_back_to_id_only(self):
        manifest = {**_MANIFEST, "stickers": []}
        with tempfile.TemporaryDirectory() as directory:
            result = plan.build_plan(
                _record(), manifest, _MATCHES, Path(directory)
            )
        titles = [item.file for item in result.file_uploads]
        self.assertIn("Sticker EN Pack 99 1.png", titles)
        self.assertTrue(
            any(
                "character mapping not verified" in item
                for item in result.exceptions
            )
        )

    def test_existing_pack_category_is_not_recreated(self):
        with tempfile.TemporaryDirectory() as directory:
            result = plan.build_plan(
                _record(),
                _MANIFEST,
                _MATCHES,
                Path(directory),
                pack_category_exists=True,
            )
        self.assertEqual(result.page_creates, ())


if __name__ == "__main__":
    unittest.main()
