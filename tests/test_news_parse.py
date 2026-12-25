# SPDX-License-Identifier: CC0-1.0

"""Tests for news post parsing and banner extraction."""

import datetime
import json
import unittest
from pathlib import Path

from pipelines.news import extract, parse

FIXTURES = Path(__file__).parent / "fixtures"
OFFSET = "-07:00"


def load_post(name):
    """Build one post record from a saved detail response fixture."""
    with (FIXTURES / name).open(encoding="utf-8") as stream:
        news = json.load(stream)["data"]["news"]
    return {
        "source": "news_global",
        "language": "en",
        "post_id": news["id"],
        "title": news["title"],
        "type": news["type"],
        "category": "",
        "publish_ms": news["publishTime"],
        "link": f"https://stellasora.global/news/{news['id']}",
        "thumbnail": news["thumbnail"],
        "content_html": news["content"],
    }


class ParseDatetimeTest(unittest.TestCase):
    def test_after_maintenance_date(self):
        moment, after = parse.parse_datetime("Dec. 03, 2026 after maintenance")
        self.assertEqual(moment, datetime.date(2026, 12, 3))
        self.assertTrue(after)

    def test_full_datetime(self):
        moment, after = parse.parse_datetime("Nov. 16, 2026 21:00 (UTC-7)")
        self.assertEqual(moment, datetime.datetime(2026, 11, 16, 21, 0))
        self.assertFalse(after)

    def test_seconds_are_dropped(self):
        moment, _ = parse.parse_datetime("Dec. 29, 2025 12:59:59 (UTC-7)")
        self.assertEqual(moment, datetime.datetime(2025, 12, 29, 12, 59))

    def test_unparseable(self):
        self.assertEqual(parse.parse_datetime("to be announced"), (None, False))

    def test_invalid_day(self):
        self.assertEqual(
            parse.parse_datetime("Feb. 30, 2026"), (None, False)
        )

    def test_invalid_time(self):
        self.assertEqual(
            parse.parse_datetime("Dec. 03, 2026 25:99 (UTC-7)"),
            (None, False),
        )


class RecruitmentTest(unittest.TestCase):
    def test_multi_banner_post(self):
        post = load_post("news_detail_kaede.json")
        blocks = parse.content_blocks(post["content_html"])
        banners = parse.extract_recruitment(blocks)
        self.assertEqual(len(banners), 2)
        trekker, disc = banners
        self.assertEqual(trekker["name"], "Upturned Lips in Rosy Glow")
        self.assertEqual(trekker["kind"], "trekker")
        self.assertEqual(
            trekker["featured"], ["Kaede", "Kasimira", "Noya"]
        )
        self.assertEqual(
            trekker["start_raw"], "Dec. 03, 2026 after maintenance"
        )
        self.assertEqual(trekker["end_raw"], "Dec. 21, 2026 19:59 (UTC-7)")
        self.assertEqual(trekker["problems"], [])
        self.assertTrue(trekker["image_url"].endswith("73R9FOsR.png"))
        self.assertEqual(disc["name"], "This Is ... My One and Only Treasure")
        self.assertEqual(disc["kind"], "disc")
        self.assertEqual(
            disc["featured"],
            ["Labor of Love", "Twin Moon Mischief", "Unknown Fragrance"],
        )
        self.assertTrue(disc["image_url"].endswith("P1711vX3.jpg"))

    def test_dual_five_star_banners(self):
        blocks = [
            ("image", "https://example.invalid/trekker.png"),
            ("text", "Exclusive recruitment event: Dual Trekker "
                     "will begin soon!"),
            ("text", "Start: Dec. 21, 2026 after maintenance"),
            ("text", "End: Jan. 11, 2027 19:59 (UTC-7)"),
            ("text", "the chance of getting ★5 Trekkers, Alpha "
                     "and Beta, and ★4 Trekkers, Gamma and "
                     "Delta, is boosted"),
            ("image", "https://example.invalid/disc.png"),
            ("text", "Exclusive recruitment event: Dual Disc "
                     "will begin soon!"),
            ("text", "Start: Dec. 21, 2026 after maintenance"),
            ("text", "End: Jan. 11, 2027 19:59 (UTC-7)"),
            ("text", "the chance of getting ★5 Runic Discs "
                     "[Alpha] and [Beta], as well as ★4 Runic "
                     "Discs [Gamma] and [Delta], is boosted"),
        ]
        trekker, disc = parse.extract_recruitment(blocks)
        self.assertEqual(trekker["kind"], "trekker")
        self.assertEqual(
            trekker["featured"], ["Alpha", "Beta", "Gamma", "Delta"])
        self.assertEqual(trekker["problems"], [])
        self.assertEqual(disc["kind"], "disc")
        self.assertEqual(
            disc["featured"], ["Alpha", "Beta", "Gamma", "Delta"])
        self.assertEqual(disc["problems"], [])

    def test_explicit_start_times(self):
        post = load_post("news_detail_wraith.json")
        blocks = parse.content_blocks(post["content_html"])
        banners = parse.extract_recruitment(blocks)
        self.assertEqual(len(banners), 2)
        self.assertEqual(banners[0]["name"], "Silver Shattering the Dark")
        self.assertEqual(
            banners[0]["start_raw"], "Nov. 16, 2026 21:00 (UTC-7)"
        )
        self.assertEqual(
            banners[0]["featured"], ["Wraith", "Ann", "Shimiao"]
        )
        self.assertEqual(banners[1]["name"], "Springlight Intoxication")
        self.assertEqual(
            banners[1]["featured"],
            ["Chronicles of Spring", "Emerald Dream", "Rainy Tune"],
        )


class MaintenanceTest(unittest.TestCase):
    def test_window(self):
        post = load_post("news_detail_maintenance.json")
        text = parse.blocks_text(parse.content_blocks(post["content_html"]))
        window = parse.extract_maintenance_window(text)
        self.assertEqual(
            window,
            (
                datetime.datetime(2026, 12, 3, 20, 0),
                datetime.datetime(2026, 12, 4, 2, 0),
            ),
        )

    def test_mentions(self):
        post = load_post("news_detail_maintenance.json")
        text = parse.blocks_text(parse.content_blocks(post["content_html"]))
        mentions = parse.extract_mentions(text)
        by_name = {m["name"]: m for m in mentions}
        self.assertIn("Sniper of the Meowverse", by_name)
        self.assertEqual(
            by_name["Sniper of the Meowverse"]["five_star"], "Chaton"
        )
        self.assertEqual(by_name["Sniper of the Meowverse"]["kind"], "trekker")
        self.assertIn("Your Heart in Meow Sights", by_name)
        self.assertEqual(
            by_name["Your Heart in Meow Sights"]["five_star"],
            "The Cat's Treasure",
        )

    def test_maintenance_window_stops_at_next_section(self):
        text = (
            "✦ Maintenance Period ✦\n"
            "✦ New Content ✦\n"
            "Start: Dec. 03, 2026 20:00 (UTC-7)\n"
            "End: Dec. 04, 2026 02:00 (UTC-7)\n"
        )
        self.assertIsNone(parse.extract_maintenance_window(text))


class BuildBannersTest(unittest.TestCase):
    def test_after_maintenance_start_resolves(self):
        posts = [
            load_post("news_detail_kaede.json"),
            load_post("news_detail_maintenance.json"),
        ]
        banners, exceptions = extract.build_banners(posts, OFFSET)
        by_name = {b["name"]: b for b in banners}
        kaede = by_name["Upturned Lips in Rosy Glow"]
        self.assertEqual(kaede["status"], "extracted")
        self.assertEqual(kaede["stated_start"], "2026-12-03")
        self.assertEqual(kaede["start_iso"], "2026-12-04T02:00-07:00")
        self.assertEqual(kaede["end_iso"], "2026-12-21T19:59-07:00")
        # The maintenance post's mentions corroborate the Chaton rerun
        # banners, which no post in this set announces in full
        sniper = by_name["Sniper of the Meowverse"]
        self.assertEqual(sniper["status"], "exception")
        self.assertTrue(
            any("Sniper of the Meowverse" in e for e in exceptions)
        )

    def test_maintenance_exception_replaces_post_window(self):
        posts = [
            load_post("news_detail_kaede.json"),
            load_post("news_detail_maintenance.json"),
        ]
        window = (
            datetime.datetime(2026, 12, 3, 20, 30),
            datetime.datetime(2026, 12, 4, 2, 30),
        )
        banners, _ = extract.build_banners(
            posts, OFFSET, maintenance_exceptions=[window])
        kaede = {b["name"]: b for b in banners}[
            "Upturned Lips in Rosy Glow"]
        self.assertEqual(kaede["start_iso"], "2026-12-04T02:30-07:00")


if __name__ == "__main__":
    unittest.main()
