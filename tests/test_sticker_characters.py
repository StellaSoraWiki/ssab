# SPDX-License-Identifier: CC0-1.0

"""Sticker character name resolution tests."""

import unittest

from pipelines.stickers import characters

_TABLE = {
    108: {"EN": "Kasimira", "KR": "카시미라"},
    114: {"EN": "Chaton", "KR": "샤통"},
    121: {"EN": "Kaede", "KR": "카에데"},
    132: {"EN": "Minova", "KR": "미네르바"},
}


class ResolveFilenameTest(unittest.TestCase):
    def test_single_character_with_sequence(self):
        self.assertEqual(
            characters.resolve_filename("카에데3.png", "KR", _TABLE),
            ([121], 3),
        )

    def test_multi_character_filename(self):
        self.assertEqual(
            characters.resolve_filename(
                "샤통 & 카시미라.png", "KR", _TABLE
            ),
            ([114, 108], None),
        )

    def test_unknown_character_raises(self):
        with self.assertRaises(ValueError):
            characters.resolve_filename("없는캐릭터1.png", "KR", _TABLE)

    def test_generated_table_has_pack_characters(self):
        table = characters.load_table()
        self.assertEqual(table[121]["EN"], "Kaede")
        self.assertEqual(table[132]["EN"], "Minova")
        self.assertEqual(table[132]["KR"], "미네르바")


class DeriveRowsTest(unittest.TestCase):
    def test_rows_follow_english_order(self):
        record = {
            "files": {
                "EN": [{"name": "01.png"}, {"name": "02.png"},
                       {"name": "03.png"}],
                "KR": [
                    {"name": "샤통 & 카시미라.png"},
                    {"name": "카에데1.png"},
                    {"name": "샤통1.png"},
                ],
            }
        }
        matches = {"KR": ({0: {"index": 1}, 1: {"index": 2},
                           2: {"index": 0}}, [])}
        rows, exceptions = characters.derive_rows(
            record, matches, table=_TABLE
        )
        self.assertEqual(exceptions, [])
        self.assertEqual(
            rows,
            [
                {"character": "Kaede", "id": 1},
                {"character": "Chaton", "id": 1},
                {
                    "character": "Chaton",
                    "id": 2,
                    "categories": ["Chaton", "Kasimira"],
                },
            ],
        )

    def test_unknown_name_becomes_exception(self):
        record = {
            "files": {
                "EN": [{"name": "01.png"}],
                "KR": [{"name": "없는캐릭터1.png"}],
            }
        }
        matches = {"KR": ({0: {"index": 0}}, [])}
        rows, exceptions = characters.derive_rows(
            record, matches, table=_TABLE
        )
        self.assertEqual(rows, [])
        self.assertEqual(len(exceptions), 1)
        self.assertIn("unknown KR character", exceptions[0])


if __name__ == "__main__":
    unittest.main()
