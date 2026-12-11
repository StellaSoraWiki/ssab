# SPDX-License-Identifier: CC0-1.0

"""Tests for the Grok ingest driver.

The driver runs against the archived raw dumps with the storage
data directory pointed at a temporary folder, so the real pools
are never touched.
"""

import contextlib
import io
import json
from pathlib import Path
import shutil
import tempfile
import unittest
from unittest import mock

from core import storage
from core.config import ROOT
from pipelines.posts.tracker import grok_ingest

ARCHIVE = ROOT / "data" / "grok_raw"
FIRST = "2026-12-05_19.21.48.txt"
SECOND = "2026-12-06_15.48.txt"


class GrokIngestTest(unittest.TestCase):
    def setUp(self):
        self.data = tempfile.TemporaryDirectory()
        self.addCleanup(self.data.cleanup)
        patcher = mock.patch.object(storage, "DATA", Path(self.data.name))
        self.addCleanup(patcher.stop)
        patcher.start()
        self.fed = tempfile.TemporaryDirectory()
        self.addCleanup(self.fed.cleanup)

    def _feed(self, name):
        target = Path(self.fed.name) / name
        shutil.copyfile(ARCHIVE / name, target)
        return target

    def _pool(self, lang):
        try:
            return storage.load_json(f"smp_posts_timeline_{lang}.json")
        except FileNotFoundError:
            return []

    def test_first_file_inserts_every_unique_post(self):
        summary = grok_ingest.ingest(self._feed(FIRST))
        self.assertEqual(summary["blocks"], 59)
        self.assertEqual(summary["new"], 56)
        self.assertEqual(
            summary["new_by_language"], {"EN": 19, "JP": 19, "KR": 18}
        )
        self.assertEqual(summary["duplicates_skipped"], 3)
        self.assertEqual(summary["errors"], 0)
        self.assertEqual(
            sum(len(self._pool(lang)) for lang in ("EN", "JP", "KR")), 56
        )
        archived = Path(self.data.name) / "grok_raw" / FIRST
        self.assertEqual(archived.read_bytes(), (ARCHIVE / FIRST).read_bytes())

    def test_second_file_reports_the_overlap_as_duplicates(self):
        grok_ingest.ingest(self._feed(FIRST))
        summary = grok_ingest.ingest(self._feed(SECOND))
        self.assertEqual(summary["blocks"], 59)
        self.assertEqual(summary["new"], 4)
        self.assertEqual(
            summary["new_by_language"], {"EN": 1, "JP": 2, "KR": 1}
        )
        self.assertEqual(summary["duplicates_skipped"], 55)
        self.assertEqual(summary["errors"], 0)
        counts = {
            lang: len(self._pool(lang)) for lang in ("EN", "JP", "KR")
        }
        self.assertEqual(counts, {"EN": 20, "JP": 21, "KR": 19})

    def test_reingest_inserts_nothing(self):
        grok_ingest.ingest(self._feed(FIRST))
        summary = grok_ingest.ingest(self._feed(FIRST))
        self.assertEqual(summary["new"], 0)
        self.assertEqual(summary["duplicates_skipped"], 59)

    def test_dry_run_writes_nothing(self):
        summary = grok_ingest.ingest(self._feed(FIRST), dry_run=True)
        self.assertEqual(summary["new"], 56)
        self.assertTrue(summary["dry_run"])
        self.assertFalse((Path(self.data.name) / "ssab.db").exists())
        self.assertFalse((Path(self.data.name) / "grok_raw").exists())

    def test_pool_posts_carry_source_and_parser_flags(self):
        grok_ingest.ingest(self._feed(FIRST))
        en = {post["id"]: post for post in self._pool("EN")}
        post = en["2129048126455439653"]
        self.assertEqual(post["source"], "grok")
        self.assertEqual(post["account"], "StellaSoraEN")
        self.assertEqual(
            post["url"],
            "https://x.com/StellaSoraEN/status/2129048126455439653",
        )
        self.assertEqual(
            post["images"], ["https://pbs.twimg.com/media/HYsCCphaUAAaUxk.jpg"]
        )
        self.assertEqual(post["type"], "original")
        jp = {post["id"]: post for post in self._pool("JP")}
        repost = jp["2128800425189224908"]
        self.assertEqual(repost["type"], "repost")
        self.assertTrue(repost["content_truncated"])

    def test_main_prints_one_json_summary_line(self):
        fed = self._feed(FIRST)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            status = grok_ingest.main([str(fed)])
        self.assertEqual(status, 0)
        lines = [line for line in out.getvalue().splitlines() if line.strip()]
        self.assertEqual(len(lines), 1)
        self.assertEqual(json.loads(lines[0])["new"], 56)

    def test_main_missing_file_fails(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            status = grok_ingest.main([str(Path(self.fed.name) / "nope.txt")])
        self.assertEqual(status, 1)
        self.assertIn("error", json.loads(out.getvalue()))


if __name__ == "__main__":
    unittest.main()
