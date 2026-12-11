# SPDX-License-Identifier: CC0-1.0

"""Tests for the tracker feeds as registry source definitions.

The definitions in sources/posts.yaml are the live source of truth
for the tracker polls and the SMP backfill hunt's searches.
"""

import importlib.util
import os
from pathlib import Path
import unittest
from unittest import mock

from core import registry
from core.config import ROOT, load_flags

_ENV = {
    "PACCHI_BASE": "https://pacchi.example.invalid",
    "X_ACCOUNT_EN": "en_account",
    "X_ACCOUNT_JP": "jp_account",
    "X_ACCOUNT_KR": "kr_account",
    "BILIBILI_ACCOUNT": "cn_account",
}


def _registry_tool():
    path = ROOT / "tools" / "source_registry.py"
    spec = importlib.util.spec_from_file_location("source_registry", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class TrackerSourcesTest(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.dict(os.environ, _ENV)
        self.addCleanup(patcher.stop)
        patcher.start()
        self.sources = registry.load_sources("posts")
        self.flags = load_flags("sources/posts")

    def test_definitions_validate(self):
        tool = _registry_tool()
        for key, definition in self.sources.items():
            written = {k: v for k, v in definition.items() if k != "area"}
            self.assertEqual(tool._validate_source(key, written), [])

    def test_search_sources_carry_their_series_queries(self):
        found = {}
        for key, definition in self.sources.items():
            options = definition.get("options") or {}
            if options.get("store") != "search":
                continue
            self.assertEqual(definition["kind"], "pacchi_search", key)
            self.assertTrue(options["queries"], key)
            found[(options["series"], definition["language"])] = list(
                options["queries"]
            )
            self.assertEqual(definition["query"], options["queries"][0], key)
        self.assertEqual(
            set(found),
            {
                ("nova_manga", "EN"),
                ("nova_manga", "JP"),
                ("nova_doodles", "EN"),
                ("nova_doodles", "JP"),
                ("nova_doodles", "KR"),
                ("misti", "EN"),
                ("misti", "JP"),
                ("misti", "KR"),
                ("trekker_tidbits", "EN"),
                ("trekker_tidbits", "JP"),
                ("trekker_tidbits", "KR"),
                ("client_observation", "EN"),
                ("nova_combined_kr", "KR"),
                ("stickers", "EN"),
                ("stickers", "JP"),
                ("stickers", "KR"),
            },
        )
        # The Misti KR fallbacks, in try order
        self.assertEqual(
            found[("misti", "KR")],
            [
                "미스티인 취재 일기",
                "미스티의 취재 일기",
                "미스티 취재 일기",
                "취재 일기",
            ],
        )

    def test_odyssey_sources_mirror_the_flags_queries(self):
        for lang, query in self.flags["odyssey_queries"].items():
            definition = self.sources[f"odyssey_{lang.lower()}"]
            self.assertEqual(definition["kind"], "pacchi_search")
            self.assertEqual(definition["query"], query)
            self.assertEqual(definition["options"]["store"], "odyssey")

    def test_timeline_source_per_language(self):
        for lang in self.flags["languages"]:
            definition = self.sources[f"timeline_{lang.lower()}"]
            self.assertEqual(definition["kind"], "pacchi_timeline")
            self.assertEqual(definition["language"], lang)
            self.assertEqual(definition["options"]["store"], "timeline")

    def test_cn_source_is_a_bilibili_feed(self):
        definition = self.sources["cn_bilibili"]
        self.assertEqual(definition["kind"], "bilibili_feed")
        self.assertEqual(definition["language"], "CN")
        self.assertEqual(definition["options"]["store"], "cn")

    def test_every_source_routes_to_a_store(self):
        for key, definition in self.sources.items():
            store = (definition.get("options") or {}).get("store")
            self.assertIn(
                store, ("timeline", "odyssey", "search", "cn", "grok"), key
            )


if __name__ == "__main__":
    unittest.main()
