# SPDX-License-Identifier: CC0-1.0

"""Tests for the official news connector."""

import unittest
from unittest import mock

from connectors import official_news


class FakeResponse:
    def __init__(self, payload, status_code=200):
        self.payload = payload
        self.status_code = status_code

    def raise_for_status(self):
        if self.status_code >= 400:
            raise official_news.requests.HTTPError(self.status_code)

    def json(self):
        return self.payload


class FakeSession:
    """Serve canned API documents keyed by URL suffix."""

    def __init__(self, documents):
        self.documents = documents
        self.headers = {}
        self.requested = []

    def get(self, url, params=None, timeout=None):
        self.requested.append((url, params, timeout))
        if params and params.get("index", 1) > 1:
            return FakeResponse(
                {"code": 0, "data": {"rows": [], "count": 1}}
            )
        for suffix, payload in self.documents.items():
            if url.endswith(suffix):
                return FakeResponse(payload)
        raise AssertionError(f"unexpected URL {url}")


def documents():
    return {
        "/api/resource/news-type": {
            "code": 0,
            "data": [{"value": 1, "label": "Notices"}],
        },
        "/api/resource/news": {
            "code": 0,
            "data": {"rows": [{"id": 7}], "count": 1},
        },
        "/api/resource/news/detail": {
            "code": 0,
            "data": {
                "news": {
                    "id": 7,
                    "title": "Title",
                    "type": 1,
                    "typeLabel": "Notices",
                    "publishTime": 123,
                    "thumbnail": "",
                    "content": "<p>Body</p>",
                }
            },
        },
    }


class OfficialNewsConnectorTest(unittest.TestCase):
    def poll(self, state=None):
        session = FakeSession(documents())
        source = {
            "endpoint": "https://example.invalid/",
            "language": "EN",
        }
        with mock.patch.object(
            official_news.requests, "Session", return_value=session
        ):
            records, next_state = official_news.poll(
                "news_en", source, state or {}
            )
        return session, records, next_state

    def test_poll_maps_labels_and_builds_record(self):
        _, records, state = self.poll()
        self.assertEqual(len(records), 1)
        record = records[0]
        self.assertEqual(record["category"], "notice")
        self.assertEqual(
            record["link"], "https://example.invalid/news/7"
        )
        self.assertEqual(state["seen_ids"], [7])

    def test_poll_skips_known_posts(self):
        _, records, state = self.poll({"seen_ids": [7]})
        self.assertEqual(records, [])
        self.assertEqual(state["seen_ids"], [7])

    def test_detail_url_styles(self):
        self.assertEqual(
            official_news._detail_url("https://x.invalid", "path", 7),
            "https://x.invalid/api/resource/news/7",
        )
        self.assertEqual(
            official_news._detail_url("https://x.invalid", "query", 7),
            "https://x.invalid/api/resource/news/detail",
        )


if __name__ == "__main__":
    unittest.main()
