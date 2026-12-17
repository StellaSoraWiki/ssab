# SPDX-License-Identifier: CC0-1.0

"""Tests for operator-verified counterpart match exceptions."""

import unittest
from unittest import mock

from pipelines.posts.tracker import tracker_main as tr


def _post(pid, timestamp_ms=0):
    return {
        "id": pid,
        "timestamp_ms": timestamp_ms,
        "date_utc": "2026-01-01T00:00:00Z",
        "url": f"https://example.invalid/{pid}",
        "text": "",
        "images": [f"https://example.invalid/{pid}.jpg"],
        "videos": [],
    }


class MatchExceptionsTest(unittest.TestCase):
    def test_exception_allows_rejected_distance(self):
        en = _post("en1")
        jp = _post("jp1")
        with (
            mock.patch.object(
                tr, "load_match_exceptions", return_value={("en1", "JP"): "jp1"}
            ),
            mock.patch.object(tr, "score_vs_en", return_value=(52, 0, False)),
        ):
            entry, chosen = tr.match_counterpart(en, "JP", [jp], False, "ref")
        self.assertEqual(chosen, "jp1")
        self.assertEqual(entry["confidence"], "high")
        self.assertEqual(entry["how"], "operator exception")
        self.assertEqual(entry["distance"], 52)

    def test_without_exception_distance_still_rejects(self):
        en = _post("en1")
        jp = _post("jp1")
        with (
            mock.patch.object(tr, "load_match_exceptions", return_value={}),
            mock.patch.object(tr, "score_vs_en", return_value=(52, 0, False)),
        ):
            entry, chosen = tr.match_counterpart(en, "JP", [jp], False, "ref")
        self.assertIsNone(chosen)
        self.assertEqual(entry["confidence"], "rejected")


if __name__ == "__main__":
    unittest.main()
