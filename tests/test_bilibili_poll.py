# SPDX-License-Identifier: CC0-1.0

"""Tests for the Bilibili connector's runtime poll interface."""

import unittest
from unittest import mock

from connectors import bilibili

SOURCE = {
    "kind": "bilibili_feed",
    "enabled": True,
    "account": "cn_account",
    "language": "CN",
    "endpoint": "https://api.bilibili.com/x/polymer/web-dynamic/v1",
    "options": {"store": "cn"},
}


def _item(opus_id):
    return {"opus_id": opus_id, "content": f"text {opus_id}", "cover": None}


def _record(opus_id):
    return {
        "account": "cn_account",
        "id": str(opus_id),
        "timestamp_ms": 1000,
        "date_utc": "1970-01-01T00:00:01Z",
        "text": f"text {opus_id}",
        "images": [],
        "videos": [],
        "url": f"https://www.bilibili.com/opus/{opus_id}",
    }


class BilibiliPollTest(unittest.TestCase):
    def _wire(self, known, feed_pages, details=None):
        details = details or {}
        patcher = mock.patch.object(
            bilibili,
            "load_existing",
            return_value=(dict(known), {"backfill_complete": True}),
        )
        self.addCleanup(patcher.stop)
        patcher.start()
        feed = mock.Mock(side_effect=feed_pages)
        patcher = mock.patch.object(bilibili, "fetch_feed_page", feed)
        self.addCleanup(patcher.stop)
        patcher.start()
        def _detail(pid, max_retries=None):
            outcome = details[pid]
            if isinstance(outcome, Exception):
                raise outcome
            return outcome

        detail = mock.Mock(side_effect=_detail)
        patcher = mock.patch.object(bilibili, "fetch_detail", detail)
        self.addCleanup(patcher.stop)
        patcher.start()
        return feed, detail

    def test_poll_skips_a_pool_without_a_completed_backfill(self):
        with mock.patch.object(
            bilibili, "load_existing", return_value=({}, {})
        ):
            with mock.patch.object(bilibili, "fetch_feed_page") as feed:
                records, state = bilibili.poll("cn_bilibili", SOURCE, {})
        self.assertEqual(records, [])
        self.assertEqual(feed.call_count, 0)
        self.assertEqual(state["errors"][0][0], "cn_poll_skipped")
        self.assertEqual(state["new_ids"], [])

    def test_poll_fetches_details_only_for_new_posts_and_stops(self):
        known = {"1": _record(1)}
        feed, detail = self._wire(
            known,
            feed_pages=[
                ([_item(2), _item(1)], "off2", True),
                ([_item(1)], None, True),
            ],
            details={"2": (2, ["https://img.example.invalid/2.png"])},
        )
        records, state = bilibili.poll("cn_bilibili", SOURCE, {})
        self.assertEqual([r["post_id"] for r in records], ["2"])
        self.assertEqual(records[0]["images"], ["https://img.example.invalid/2.png"])
        self.assertEqual(detail.call_count, 1)
        self.assertEqual(state["new_ids"], ["2"])
        self.assertEqual(state["errors"], [])
        # The second page is entirely known: the incremental stop
        self.assertEqual(feed.call_count, 2)

    def test_poll_reports_a_failed_detail_and_keeps_polling(self):
        feed, _ = self._wire(
            {},
            feed_pages=[([_item(3), _item(2)], None, False)],
            details={
                "3": bilibili.DetailFailed("no detail"),
                "2": (2, []),
            },
        )
        records, state = bilibili.poll("cn_bilibili", SOURCE, {})
        self.assertEqual([r["post_id"] for r in records], ["2"])
        self.assertEqual(
            state["errors"], [["cn_detail_failed", "CN post 3: no detail"]]
        )

    def test_poll_reports_a_blocked_feed_and_keeps_what_it_has(self):
        feed, _ = self._wire(
            {},
            feed_pages=[
                ([_item(2)], "off2", True),
                bilibili.BiliBlocked("blocked"),
            ],
            details={"2": (2, [])},
        )
        records, state = bilibili.poll("cn_bilibili", SOURCE, {})
        self.assertEqual([r["post_id"] for r in records], ["2"])
        self.assertEqual(state["errors"][0][0], "cn_fetch_blocked")
        self.assertIn("CN feed page 2", state["errors"][0][1])


if __name__ == "__main__":
    unittest.main()
