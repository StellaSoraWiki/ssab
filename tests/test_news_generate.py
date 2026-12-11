# SPDX-License-Identifier: CC0-1.0

"""Tests for banner page rendering and plan building."""

import unittest

from pipelines.news import generate

OFFSET = "-07:00"


def make_banner(**overrides):
    banner = {
        "banner_key": "Upturned Lips in Rosy Glow|2026-12-03",
        "name": "Upturned Lips in Rosy Glow",
        "kind": "trekker",
        "stated_start": "2026-12-03",
        "start_iso": "2026-12-04T02:00-07:00",
        "end_iso": "2026-12-21T19:59-07:00",
        "featured": ["Kaede", "Kasimira", "Noya"],
        "image_url": "https://example.invalid/cover.png",
        "en_post_id": 5259,
        "jp_post_id": None,
        "tw_post_id": None,
        "localized_names": {},
        "rerun": False,
        "status": "extracted",
        "exception": "",
        "page_title": "",
    }
    banner.update(overrides)
    return banner


class RenderPageTest(unittest.TestCase):
    def test_trekker_page(self):
        text = generate.render_page(
            make_banner(),
            "Boundless Journey, Endless Romance/2026-11-12",
            ["This Is ... My One and Only Treasure/2026-12-03"],
            "",
            OFFSET,
        )
        self.assertIn(
            "| image = Banner Upturned Lips in Rosy Glow 2026-12-03 EN.png",
            text,
        )
        self.assertIn("| type = Limited Trekker Banner", text)
        self.assertIn("| start = 2026-12-04T02:00-07:00", text)
        self.assertIn(
            "| prev = [[Boundless Journey, Endless Romance/2026-11-12]]",
            text,
        )
        self.assertIn(
            "| alongside = "
            "[[This Is ... My One and Only Treasure/2026-12-03]]",
            text,
        )
        self.assertNotIn("| next =", text)
        self.assertIn(
            "'''Upturned Lips in Rosy Glow''' is a Limited Trekker Banner "
            "in ''[[Stella Sora]]''.",
            text,
        )
        self.assertIn(
            "{{Countdown|start-time=2026-12-04T02:00-07:00"
            "|end-time=2026-12-21T19:59-07:00}}",
            text,
        )
        self.assertIn("{{BannerDrops|Kaede|Kasimira|Noya}}", text)

    def test_disc_page_puts_type_last(self):
        banner = make_banner(
            banner_key="This Is ... My One and Only Treasure|2026-12-03",
            name="This Is ... My One and Only Treasure",
            kind="disc",
            featured=["Labor of Love", "Twin Moon Mischief",
                      "Unknown Fragrance"],
            image_url="https://example.invalid/cover.jpg",
        )
        text = generate.render_page(banner, "", [], "", OFFSET)
        self.assertIn(
            "{{BannerDrops|Labor of Love|Twin Moon Mischief"
            "|Unknown Fragrance|type=disc}}",
            text,
        )
        self.assertIn("EN.jpg", text)


class BuildPlanTest(unittest.TestCase):
    def setUp(self):
        self.wiki_pages = {
            "Boundless Journey, Endless Romance/2026-11-12": {
                "image": "Banner Boundless Journey, Endless Romance "
                         "2026-11-12 EN.png",
                "type": "Limited Trekker Banner",
                "series": "Boundless Journey, Endless Romance",
                "start": "2026-11-13T02:00-07:00",
                "end": "2026-12-03T19:59-07:00",
                "prev": "[[Stardust Rising in the Light/2026-10-26]]",
                "alongside": "[[Untrodden Lands Seen In Dreams/2026-11-12]]",
                "next": "",
            },
            "Untrodden Lands Seen In Dreams/2026-11-12": {
                "image": "Banner Untrodden Lands Seen In Dreams "
                         "2026-11-12 EN.jpg",
                "type": "Limited Disc Banner",
                "series": "Untrodden Lands Seen In Dreams",
                "start": "2026-11-13T02:00-07:00",
                "end": "2026-12-03T19:59-07:00",
                "prev": "[[If Only I Could Touch the Stars/2026-10-26]]",
                "alongside": "[[Boundless Journey, Endless Romance/2026-11-12]]",
                "next": "",
            },
        }

    def test_creates_missing_page_and_links_predecessor(self):
        banner = make_banner()
        plan = generate.build_plan([banner], self.wiki_pages, OFFSET)
        self.assertEqual(len(plan["creates"]), 1)
        create = plan["creates"][0]
        self.assertEqual(
            create["title"], "Upturned Lips in Rosy Glow/2026-12-03"
        )
        self.assertIn(
            "| prev = [[Boundless Journey, Endless Romance/2026-11-12]]",
            create["text"],
        )
        edits = {
            (e["title"], e["field"]): e for e in plan["link_edits"]
        }
        key = ("Boundless Journey, Endless Romance/2026-11-12", "next")
        self.assertIn(key, edits)
        self.assertEqual(
            edits[key]["value"], "Upturned Lips in Rosy Glow/2026-12-03"
        )
        self.assertEqual(
            edits[key]["summary_key"], "banner_page_add_next"
        )
        self.assertEqual(len(plan["uploads"]), 1)
        self.assertEqual(plan["exceptions"], [])

    def test_existing_page_is_not_recreated(self):
        banner = make_banner(
            banner_key="Boundless Journey, Endless Romance|2026-11-12",
            name="Boundless Journey, Endless Romance",
            stated_start="2026-11-12",
            start_iso="2026-11-13T02:00-07:00",
            end_iso="2026-12-03T19:59-07:00",
            featured=["Leafia", "Ridge", "Amber"],
            en_post_id=5083,
        )
        plan = generate.build_plan([banner], self.wiki_pages, OFFSET)
        self.assertEqual(plan["creates"], [])
        self.assertEqual(plan["uploads"], [])

    def test_series_name_punctuation_still_matches_existing_page(self):
        banner = make_banner(
            banner_key="Warm Up Before Jumping In|2026-07-20",
            name="Warm Up Before Jumping In",
            stated_start="2026-07-20",
            start_iso="2026-07-21T02:00-07:00",
            end_iso="2026-08-10T19:59-07:00",
            featured=["Suntide Willow", "Teresa", "Coronis"],
            en_post_id=3983,
        )
        wiki_pages = {
            "Warm Up Before Jumping In!/2026-07-20": {
                "image": "Banner Warm Up Before Jumping In! "
                         "2026-07-20 EN.png",
                "type": "Limited Trekker Banner",
                "series": "Warm Up Before Jumping In!",
                "start": "2026-07-20T20:00-07:00",
                "end": "2026-08-10T19:59-07:00",
            },
        }
        plan = generate.build_plan([banner], wiki_pages, OFFSET)
        self.assertEqual(plan["creates"], [])
        self.assertEqual(
            banner["page_title"], "Warm Up Before Jumping In!/2026-07-20"
        )

    def test_exception_banner_is_not_an_existing_page_match(self):
        # A mention-only record shares its window with a new banner;
        # the new banner must still be created under its own title
        mention = make_banner(
            banner_key="A Breezy Romance|2026-07-20",
            name="A Breezy Romance",
            stated_start="2026-07-20",
            start_iso="2026-07-21T02:00-07:00",
            end_iso="2026-08-10T19:59-07:00",
            featured=["Nazuka"],
            en_post_id=4013,
            status="exception",
            exception="announced only in a compact mention",
        )
        banner = make_banner(
            banner_key="Warm Up Before Jumping In|2026-07-20",
            name="Warm Up Before Jumping In",
            stated_start="2026-07-20",
            start_iso="2026-07-21T02:00-07:00",
            end_iso="2026-08-10T19:59-07:00",
            featured=["Suntide Willow", "Teresa", "Coronis"],
            en_post_id=3983,
        )
        plan = generate.build_plan([mention, banner], {}, OFFSET)
        titles = [c["title"] for c in plan["creates"]]
        self.assertEqual(
            titles, ["Warm Up Before Jumping In/2026-07-20"]
        )

    def test_rerun_does_not_chain_to_first_run_track(self):
        first = make_banner(
            banner_key="Silver Shattering the Dark|2026-02-23",
            name="Silver Shattering the Dark",
            stated_start="2026-02-23",
            start_iso="2026-02-23T20:00-07:00",
            end_iso="2026-03-16T19:59-07:00",
            featured=["Wraith", "Ann", "Shimiao"],
            en_post_id=4000,
        )
        rerun = make_banner(
            banner_key="Silver Shattering the Dark|2026-11-16",
            name="Silver Shattering the Dark",
            stated_start="2026-11-16",
            start_iso="2026-11-16T21:00-07:00",
            end_iso="2026-11-30T19:59-07:00",
            featured=["Wraith", "Ann", "Shimiao"],
            en_post_id=5118,
        )
        plan = generate.build_plan([first, rerun], self.wiki_pages, OFFSET)
        by_title = {c["title"]: c for c in plan["creates"]}
        # The rerun is the first banner of its track: no prev link
        self.assertNotIn(
            "| prev =", by_title["Silver Shattering the Dark/2026-11-16"]
        )
        self.assertTrue(rerun["rerun"])


if __name__ == "__main__":
    unittest.main()
