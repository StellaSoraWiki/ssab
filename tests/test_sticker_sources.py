# SPDX-License-Identifier: CC0-1.0

"""Sticker source registry tests."""

import unittest

from core import registry


class StickerSourcesTest(unittest.TestCase):
    def test_channels_declare_one_source_per_language(self):
        sources = registry.load_sources("stickers", enabled_only=True)
        languages = {
            definition["language"]: definition
            for definition in sources.values()
        }
        self.assertEqual(sorted(languages), ["EN", "JP", "KR"])
        self.assertEqual(languages["EN"]["kind"], "google_drive")
        self.assertEqual(
            languages["EN"]["options"]["locator"], "file"
        )
        self.assertEqual(languages["JP"]["kind"], "fankit")
        self.assertEqual(
            languages["JP"]["options"]["locator"], "pack_number"
        )
        self.assertEqual(languages["KR"]["kind"], "google_drive")
        self.assertEqual(
            languages["KR"]["options"]["locator"], "folder"
        )


if __name__ == "__main__":
    unittest.main()
