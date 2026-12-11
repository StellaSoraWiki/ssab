# SPDX-License-Identifier: CC0-1.0

"""Tests for cross-language banner linking."""

import unittest

from pipelines.news import extract, link
from tests.test_news_parse import load_post

OFFSET = "-07:00"


def load_foreign(name, language):
    post = load_post(name)
    post["language"] = language
    post["source"] = "news_jp" if language == "jp" else "news_stargazer"
    return post


class CrossLinkTest(unittest.TestCase):
    def setUp(self):
        posts = [
            load_post("news_detail_chaton.json"),
            load_post("news_detail_maintenance.json"),
        ]
        self.banners, _ = extract.build_banners(posts, OFFSET)
        self.by_name = {b["name"]: b for b in self.banners}

    def test_jp_counterpart_links_by_period(self):
        post = load_foreign("news_detail_jp_sniper.json", "jp")
        announcements = link.extract_jp_announcements(post)
        self.assertEqual(len(announcements), 1)
        self.assertEqual(announcements[0]["name"], "スナイピングキャット")
        self.assertEqual(announcements[0]["kind"], "trekker")
        self.assertEqual(
            announcements[0]["end_iso"], "2026-12-17T19:59-07:00"
        )
        exceptions = link.cross_link(self.banners, [post])
        self.assertEqual(exceptions, [])
        sniper = self.by_name["Sniper of the Meowverse"]
        self.assertEqual(sniper["jp_post_id"], post["post_id"])
        self.assertEqual(
            sniper["localized_names"]["jp"], "スナイピングキャット"
        )

    def test_tw_counterpart_links_by_period(self):
        post = load_foreign("news_detail_tw_sniper.json", "zh-tw")
        announcements = link.extract_tw_announcements(post)
        self.assertEqual(len(announcements), 1)
        self.assertEqual(announcements[0]["name"], "喵次元的狙擊手")
        self.assertEqual(announcements[0]["kind"], "trekker")
        self.assertEqual(
            announcements[0]["end_iso"], "2026-12-17T19:59-07:00"
        )
        exceptions = link.cross_link(self.banners, [post])
        self.assertEqual(exceptions, [])
        sniper = self.by_name["Sniper of the Meowverse"]
        self.assertEqual(sniper["tw_post_id"], post["post_id"])
        self.assertEqual(
            sniper["localized_names"]["zh-tw"], "喵次元的狙擊手"
        )

    def test_unmatched_announcement_is_an_exception(self):
        banner = dict(self.by_name["Sniper of the Meowverse"])
        banner["end_iso"] = "2027-01-01T00:00-07:00"
        post = load_foreign("news_detail_jp_sniper.json", "jp")
        exceptions = link.cross_link([banner], [post])
        self.assertEqual(len(exceptions), 1)
        self.assertIn("matched 0", exceptions[0])


if __name__ == "__main__":
    unittest.main()
