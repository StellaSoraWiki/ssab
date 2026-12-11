# SPDX-License-Identifier: CC0-1.0

"""Tests for the Pacchi connector's runtime poll interface."""

import unittest
from unittest import mock

from connectors import pacchi

BASE = "https://pacchi.example.invalid"


def _post(pid, timestamp_ms):
    return {
        "account": "acct",
        "id": pid,
        "timestamp_ms": timestamp_ms,
        "date_utc": "",
        "text": "",
        "images": [],
        "videos": [],
        "url": f"{BASE}/acct/status/{pid}",
    }


def _source(kind="pacchi_search", **overrides):
    source = {
        "kind": kind,
        "enabled": True,
        "account": "acct",
        "language": "EN",
        "endpoint": BASE,
        "query": "q1",
        "options": {},
    }
    source.update(overrides)
    return source


class _Pager:
    """Serve canned pages keyed by URL through the fetch functions."""

    def __init__(self, pages):
        self.pages = pages  # url -> (items, next_url or None)
        self.fetched = []

    def fetch(self, url):
        self.fetched.append(url)
        return url  # the URL itself is the page token

    def parse(self, raw, account):
        return self.pages.get(raw, ([], None))[0]

    def next_url(self, url, raw):
        return self.pages.get(raw, ([], None))[1]


class PacchiPollTest(unittest.TestCase):
    def setUp(self):
        pacchi._OUTAGE[0] = False
        pacchi._OUTAGE_ERROR[0] = None
        self.addCleanup(pacchi._OUTAGE.__setitem__, 0, False)
        self.addCleanup(pacchi._OUTAGE_ERROR.__setitem__, 0, None)
        patcher = mock.patch.object(pacchi, "PACCHI", BASE)
        self.addCleanup(patcher.stop)
        patcher.start()
        # These tests cover the enabled connector; the disabled
        # no-op has its own test below
        enabled = mock.patch.object(
            pacchi, "_PACCHI", {**pacchi._PACCHI, "poll_enabled": True}
        )
        self.addCleanup(enabled.stop)
        enabled.start()
        sleeper = mock.patch.object(pacchi.time, "sleep")
        self.addCleanup(sleeper.stop)
        sleeper.start()

    def _wire(self, pager):
        for name, fn in (
            ("fetch_search_page", pager.fetch),
            ("fetch_timeline_page", pager.fetch),
            ("parse_items", pager.parse),
            ("next_page_url", pager.next_url),
        ):
            patcher = mock.patch.object(pacchi, name, side_effect=fn)
            self.addCleanup(patcher.stop)
            patcher.start()

    def test_search_stops_at_the_first_all_known_page(self):
        first = pacchi.search_url("acct", "q1")
        pager = _Pager(
            {
                first: ([_post("3", 300), _post("2", 200)], "page2"),
                "page2": ([_post("1", 100)], None),
            }
        )
        self._wire(pager)
        records, state = pacchi.poll(
            "search_x_en", _source(), {"seen_ids": ["1"]}
        )
        # Both pages are merged, including the all-known overlap page
        self.assertEqual([r["post_id"] for r in records], ["1", "2", "3"])
        self.assertEqual(state["seen_ids"], ["1", "2", "3"])
        self.assertEqual(state["pages"], 2)
        self.assertEqual(state["query_counts"], {"q1": 3})
        self.assertNotIn("errors", state)

    def test_search_tries_queries_until_one_returns_posts(self):
        empty = pacchi.search_url("acct", "q1")
        hit = pacchi.search_url("acct", "q2")
        pager = _Pager({empty: ([], None), hit: ([_post("9", 900)], None)})
        self._wire(pager)
        source = _source(options={"queries": ["q1", "q2"]})
        records, state = pacchi.poll("search_x_en", source, {"seen_ids": []})
        self.assertEqual([r["post_id"] for r in records], ["9"])
        self.assertEqual(state["query_counts"], {"q1": 0, "q2": 1})
        self.assertEqual(pager.fetched, [empty, hit])

    def test_search_streams_records_through_on_record(self):
        first = pacchi.search_url("acct", "q1")
        pager = _Pager({first: ([_post("5", 500)], None)})
        self._wire(pager)
        streamed = []
        records, _ = pacchi.poll(
            "search_x_en", _source(), {"seen_ids": []},
            on_record=streamed.append,
        )
        self.assertEqual(records, [])
        self.assertEqual([r["post_id"] for r in streamed], ["5"])

    def test_outage_latches_and_is_reported_once(self):
        def boom(url):
            raise pacchi.PacchiError("down")

        with mock.patch.object(
            pacchi, "fetch_search_page", side_effect=boom
        ) as fetch:
            records, state = pacchi.poll(
                "search_x_en", _source(), {"seen_ids": []}
            )
            self.assertEqual(records, [])
            self.assertEqual(
                state["errors"],
                [
                    [
                        "pacchi_unavailable",
                        "search: skipping Pacchi fetches for the rest "
                        "of this run (down)",
                    ]
                ],
            )
            # A later poll in the same run fetches nothing and does
            # not report the outage again
            records, state = pacchi.poll(
                "search_y_en", _source(), {"seen_ids": []}
            )
            self.assertEqual(records, [])
            self.assertNotIn("errors", state)
            self.assertEqual(fetch.call_count, 1)

    def test_timeline_emits_only_posts_the_state_does_not_know(self):
        pager = _Pager(
            {
                f"{BASE}/acct": (
                    [_post("3", 300), _post("2", 200), _post("1", 100)],
                    None,
                )
            }
        )
        self._wire(pager)
        records, state = pacchi.poll(
            "timeline_en",
            _source(kind="pacchi_timeline"),
            {"seen_ids": ["1", "2"]},
        )
        self.assertEqual([r["post_id"] for r in records], ["3"])
        self.assertEqual(state["seen_ids"], ["1", "2", "3"])

    def test_missing_configuration_raises(self):
        with mock.patch.object(pacchi, "PACCHI", ""):
            with self.assertRaisesRegex(RuntimeError, "PACCHI_BASE"):
                pacchi.poll("search_x_en", _source(), {"seen_ids": []})

    def test_poll_disabled_is_a_no_op(self):
        pager = _Pager({})
        self._wire(pager)
        disabled = {**pacchi._PACCHI, "poll_enabled": False}
        with mock.patch.object(pacchi, "_PACCHI", disabled):
            with mock.patch.object(pacchi, "PACCHI", ""):
                records, state = pacchi.poll(
                    "search_x_en", _source(), {"seen_ids": ["1", "2"]}
                )
        self.assertEqual(records, [])
        self.assertEqual(state, {"seen_ids": ["1", "2"]})
        self.assertEqual(pager.fetched, [])


if __name__ == "__main__":
    unittest.main()
