# SPDX-License-Identifier: CC0-1.0

"""Tests for pool-wide sticker heads-up reporting."""

import unittest

from pipelines.posts.tracker import tracker_main as tr


def _post(pid, timestamp_ms):
    return {
        "id": pid,
        "timestamp_ms": timestamp_ms,
        "date_utc": f"2026-01-01T00:00:{timestamp_ms // 1000:02d}Z",
        "url": f"https://example.invalid/{pid}",
        "text": "Stella Sora Stickers Pack",
    }


def _pool(*posts):
    pool = {lang: [] for lang in tr.LANGS}
    pool["EN"] = list(posts)
    classified = {lang: {} for lang in tr.LANGS}
    classified["EN"] = {p["id"]: "STICKERS" for p in posts}
    return pool, classified


class StickerHeadsUpsTest(unittest.TestCase):
    def test_pooled_post_reports_without_fetch(self):
        pool, classified = _pool(_post("1", 2000))
        items, reported = tr.sticker_heads_ups(pool, classified, {"0"}, 0)
        self.assertEqual([item["id"] for item in items], ["1"])
        self.assertEqual(reported, {"0", "1"})

    def test_reported_post_does_not_repeat(self):
        pool, classified = _pool(_post("1", 2000))
        items, reported = tr.sticker_heads_ups(pool, classified, {"1"}, 0)
        self.assertEqual(items, [])
        self.assertEqual(reported, {"1"})

    def test_first_run_seeds_historical_packs(self):
        pool, classified = _pool(_post("1", 1000), _post("2", 3000))
        items, reported = tr.sticker_heads_ups(pool, classified, set(), 2000)
        self.assertEqual([item["id"] for item in items], ["2"])
        self.assertEqual(reported, {"1", "2"})


if __name__ == "__main__":
    unittest.main()
