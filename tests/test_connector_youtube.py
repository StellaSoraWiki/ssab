# SPDX-License-Identifier: CC0-1.0

"""Contract tests for the youtube connector.

The fixture feed is inline XML in the shape the channel RSS
endpoint returns; the fetch is patched so the tests run offline.
"""

import unittest
from unittest import mock

import requests

from connectors import youtube as connector

_FEED = b"""<?xml version="1.0" encoding="UTF-8"?>
<feed xmlns:yt="http://www.youtube.com/xml/schemas/2015"
      xmlns="http://www.w3.org/2005/Atom">
  <entry>
    <id>yt:video:videoNewest</id>
    <yt:videoId>videoNewest</yt:videoId>
    <title>Newest upload</title>
    <link rel="alternate"
          href="https://www.youtube.com/watch?v=videoNewest"/>
    <published>2026-01-03T09:00:00+00:00</published>
  </entry>
  <entry>
    <id>yt:video:shortMiddle</id>
    <yt:videoId>shortMiddle</yt:videoId>
    <title>Middle short</title>
    <link rel="alternate"
          href="https://www.youtube.com/shorts/shortMiddle"/>
    <published>2026-01-02T09:00:00+00:00</published>
  </entry>
  <entry>
    <id>yt:video:videoOldest</id>
    <yt:videoId>videoOldest</yt:videoId>
    <title>Oldest upload</title>
    <link rel="alternate"
          href="https://www.youtube.com/watch?v=videoOldest"/>
    <published>2026-01-01T09:00:00+00:00</published>
  </entry>
</feed>
"""

_REAL_FETCH = connector._fetch_feed
_SOURCE = {
    "kind": "youtube_rss",
    "account": "UCexample",
    "language": "EN",
}


class YoutubeParseFeedTest(unittest.TestCase):

    def test_parse_feed_reads_entries_newest_first(self):
        records = connector.parse_feed(_FEED, "EN")
        self.assertEqual(
            [record["post_id"] for record in records],
            ["videoNewest", "shortMiddle", "videoOldest"],
        )
        self.assertEqual(
            [record["form"] for record in records],
            ["watch", "shorts", "watch"],
        )
        self.assertEqual(records[0]["language"], "EN")
        self.assertEqual(records[0]["title"], "Newest upload")
        self.assertEqual(
            records[0]["published"], "2026-01-03T09:00:00+00:00"
        )
        self.assertEqual(
            records[0]["url"],
            "https://www.youtube.com/watch?v=videoNewest",
        )

    def test_parse_feed_rejects_broken_xml(self):
        with self.assertRaises(RuntimeError):
            connector.parse_feed(b"<feed><entry>", "EN")

    def test_parse_feed_rejects_an_entry_missing_a_field(self):
        broken = _FEED.replace(b"<title>Newest upload</title>", b"")
        with self.assertRaises(RuntimeError):
            connector.parse_feed(broken, "EN")


class YoutubePollTest(unittest.TestCase):

    def setUp(self):
        patcher = mock.patch.object(
            connector, "_fetch_feed", return_value=_FEED
        )
        self.addCleanup(patcher.stop)
        patcher.start()

    def test_poll_emits_new_records_and_tracks_state(self):
        records, state = connector.poll("youtube_en", _SOURCE, {})
        self.assertEqual(len(records), 3)
        self.assertEqual(
            state["seen_ids"],
            ["shortMiddle", "videoNewest", "videoOldest"],
        )
        self.assertEqual(
            state["watermark"],
            {
                "newest_id": "videoNewest",
                "newest_published": "2026-01-03T09:00:00+00:00",
                "oldest_published": "2026-01-01T09:00:00+00:00",
            },
        )
        self.assertFalse(state["window_overrun"])

    def test_poll_skips_records_the_state_already_knows(self):
        _, state = connector.poll("youtube_en", _SOURCE, {})
        records, next_state = connector.poll(
            "youtube_en", _SOURCE, state
        )
        self.assertEqual(records, [])
        self.assertEqual(next_state, state)

    def test_poll_streams_records_through_on_record(self):
        streamed = []
        records, _ = connector.poll(
            "youtube_en", _SOURCE, {}, on_record=streamed.append
        )
        self.assertEqual(records, [])
        self.assertEqual(len(streamed), 3)

    def test_poll_flags_a_window_overrun(self):
        state = {
            "seen_ids": ["videoBeforeGap"],
            "watermark": {
                "newest_id": "videoBeforeGap",
                "newest_published": "2025-12-01T09:00:00+00:00",
                "oldest_published": "2025-11-01T09:00:00+00:00",
            },
        }
        _, next_state = connector.poll("youtube_en", _SOURCE, state)
        self.assertTrue(next_state["window_overrun"])

    def test_fetch_retries_with_exponential_backoff(self):
        ok = mock.Mock(content=_FEED)
        ok.raise_for_status.return_value = None
        failures = [
            requests.ConnectionError("down"),
            requests.ConnectionError("down"),
            ok,
        ]
        with mock.patch.object(
            connector, "_fetch_feed", _REAL_FETCH
        ), mock.patch.object(
            connector.requests, "get", side_effect=failures
        ), mock.patch.object(connector.time, "sleep") as sleep:
            records, _ = connector.poll("youtube_en", _SOURCE, {})
        self.assertEqual(len(records), 3)
        start = connector._FLAGS["backoff_start_seconds"]
        self.assertEqual(
            [call.args[0] for call in sleep.call_args_list],
            [start, start * 2],
        )

    def test_poll_http_failure_raises(self):
        response = mock.Mock(status_code=404)
        response.raise_for_status.side_effect = (
            requests.HTTPError("404")
        )
        with mock.patch.object(
            connector, "_fetch_feed", _REAL_FETCH
        ), mock.patch.object(
            connector.requests, "get", return_value=response
        ), mock.patch.object(connector.time, "sleep"):
            with self.assertRaises(RuntimeError):
                connector.poll("youtube_en", _SOURCE, {})


class YoutubeWindowOverrunTest(unittest.TestCase):

    def setUp(self):
        self.records = connector.parse_feed(_FEED, "EN")
        self.state = {
            "seen_ids": ["videoBeforeGap"],
            "watermark": {
                "newest_id": "videoBeforeGap",
                "newest_published": "2025-12-01T09:00:00+00:00",
                "oldest_published": "2025-11-01T09:00:00+00:00",
            },
        }

    def test_overrun_when_the_window_skipped_unseen_uploads(self):
        self.assertTrue(
            connector.window_overrun(self.state, self.records)
        )

    def test_no_overrun_without_a_watermark(self):
        self.assertFalse(connector.window_overrun({}, self.records))

    def test_no_overrun_when_a_feed_entry_is_known(self):
        state = dict(self.state, seen_ids=["videoOldest"])
        self.assertFalse(
            connector.window_overrun(state, self.records)
        )

    def test_no_overrun_when_the_window_overlaps_the_watermark(self):
        watermark = dict(
            self.state["watermark"],
            newest_published="2026-01-02T09:00:00+00:00",
        )
        state = dict(self.state, watermark=watermark)
        self.assertFalse(
            connector.window_overrun(state, self.records)
        )


if __name__ == "__main__":
    unittest.main()
