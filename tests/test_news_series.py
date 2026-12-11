# SPDX-License-Identifier: CC0-1.0

"""Tests for banner series page planning."""

import unittest

from pipelines.news import series

TREKKER = "Limited Trekker Banner"
DISC = "Limited Disc Banner"


def banner_text(name, banner_type, drops):
    """Build a minimal banner page text for one run of a series."""
    return (
        "{{BannerData\n"
        f"| type = {banner_type}\n"
        f"| series = {name}\n"
        "}}\n"
        "{{BannerDrops|" + "|".join(drops) + "}}"
    )


def banner_record(name, first):
    return {"name": name, "featured": [first, "Second", "Third"]}


class SeriesPageTextTest(unittest.TestCase):
    def test_with_feature(self):
        text = series.series_page_text(DISC, "Labor of Love")
        self.assertEqual(
            text,
            "{{BannerSeriesTop\n"
            "|type = Limited Disc Banner\n"
            "|feature = Labor of Love\n"
            "}}\n"
            "\n"
            "== History ==\n"
            "\n"
            "{{BannerSeriesHistory\n"
            "|type = Limited Disc Banner\n"
            "}}",
        )

    def test_without_feature(self):
        text = series.series_page_text(TREKKER, "")
        self.assertNotIn("|feature", text)
        self.assertIn("{{BannerSeriesHistory", text)


class FirstDropTest(unittest.TestCase):
    def test_reads_first_item(self):
        text = banner_text("Some Series", TREKKER, ["Kaede", "Noya"])
        self.assertEqual(series.first_drop(text), "Kaede")

    def test_skips_type_parameter(self):
        text = "{{BannerDrops|type=disc|Labor of Love|Other}}"
        self.assertEqual(series.first_drop(text), "Labor of Love")

    def test_missing_block(self):
        self.assertIsNone(series.first_drop("no templates here"))


class PlanSeriesPagesTest(unittest.TestCase):
    def test_creates_missing_series_page(self):
        texts = {
            "Series A/2026-01-01": banner_text(
                "Series A", TREKKER, ["Alpha", "Beta"]
            ),
        }
        stored = series.stored_features([banner_record("Series A", "Alpha")])
        creations, reports = series.plan_series_pages(texts, set(), stored)
        self.assertEqual(reports, [])
        self.assertIn("Series A", creations)
        text, run_titles = creations["Series A"]
        self.assertIn("|feature = Alpha", text)
        self.assertEqual(run_titles, ["Series A/2026-01-01"])

    def test_existing_series_page_is_skipped(self):
        texts = {
            "Series A/2026-01-01": banner_text(
                "Series A", TREKKER, ["Alpha", "Beta"]
            ),
        }
        creations, reports = series.plan_series_pages(
            texts, {"Series A"}, {}
        )
        self.assertEqual(creations, {})
        self.assertEqual(reports, [])

    def test_multiple_types_are_reported(self):
        texts = {
            "Series A/2026-01-01": banner_text(
                "Series A", TREKKER, ["Alpha"]
            ),
            "Series A/2026-02-01": banner_text(
                "Series A", DISC, ["Alpha"]
            ),
        }
        creations, reports = series.plan_series_pages(texts, set(), {})
        self.assertEqual(creations, {})
        self.assertEqual(len(reports), 1)
        self.assertIn("more than one type", reports[0][1])

    def test_disagreeing_runs_are_reported(self):
        texts = {
            "Series A/2026-01-01": banner_text(
                "Series A", TREKKER, ["Alpha"]
            ),
            "Series A/2026-02-01": banner_text(
                "Series A", TREKKER, ["Gamma"]
            ),
        }
        stored = series.stored_features(
            [banner_record("Series A", "Alpha")]
        )
        creations, reports = series.plan_series_pages(texts, set(), stored)
        self.assertEqual(creations, {})
        self.assertEqual(len(reports), 1)
        self.assertIn("disagree on the featured item", reports[0][1])

    def test_three_disagreeing_runs_are_reported(self):
        texts = {
            f"Series A/2026-0{i}-01": banner_text(
                "Series A", TREKKER, [f"Feature {i}"]
            )
            for i in (1, 2, 3)
        }
        creations, reports = series.plan_series_pages(texts, set(), {})
        self.assertEqual(creations, {})
        self.assertEqual(len(reports), 1)
        self.assertIn("disagree on the featured item", reports[0][1])

    def test_stored_disagreement_is_reported(self):
        texts = {
            "Series A/2026-01-01": banner_text(
                "Series A", TREKKER, ["Alpha"]
            ),
        }
        stored = series.stored_features([banner_record("Series A", "Gamma")])
        creations, reports = series.plan_series_pages(texts, set(), stored)
        self.assertEqual(creations, {})
        self.assertEqual(len(reports), 1)
        self.assertIn("disagrees with the banner pages", reports[0][1])

    def test_missing_stored_feature_is_reported(self):
        texts = {
            "Series A/2026-01-01": banner_text(
                "Series A", TREKKER, ["Alpha"]
            ),
        }
        creations, reports = series.plan_series_pages(texts, set(), {})
        self.assertEqual(creations, {})
        self.assertEqual(len(reports), 1)
        self.assertIn("no featured item stored", reports[0][1])


if __name__ == "__main__":
    unittest.main()
