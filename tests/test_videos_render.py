# SPDX-License-Identifier: CC0-1.0

"""Tests for video wikitext rendering."""

import unittest

from pipelines.videos import render

KAEDE_FILED = {
    "trekker_pv": {
        "EN": ["7fKLgvSfmTU"],
        "JP": ["hnJ0C9X4qqs"],
        "KR": ["rEriEAjPS0c"],
        "CN": ["BV1Ht19zXE8r"],
        "CHT": ["cGG_DBI_oQo"],
    },
    "trekker_call": {
        "EN": ["zVzhLKYV9lA"],
        "JP": ["e-wkTxDQI-U"],
        "KR": ["tEqzN6kobv4"],
        "CHT": ["oCW5vFQPVZw"],
    },
    "guild_intro": {"EN": ["wSXQnx5CAes"]},
}

KAEDE_VIDEOS = """\
=== Videos ===
==== Trekker PV ====
'''English'''
<youtube>7fKLgvSfmTU</youtube>
'''Japanese'''
<youtube>hnJ0C9X4qqs</youtube>
'''Korean'''
<youtube>rEriEAjPS0c</youtube>
'''Chinese'''
<bilibili>BV1Ht19zXE8r</bilibili>
'''Traditional Chinese'''
<youtube>cGG_DBI_oQo</youtube>
==== Trekker's Call ====
'''English'''
<youtube>zVzhLKYV9lA</youtube>
'''Japanese'''
<youtube>e-wkTxDQI-U</youtube>
'''Korean'''
<youtube>tEqzN6kobv4</youtube>
'''Traditional Chinese'''
<youtube>oCW5vFQPVZw</youtube>
==== Guild Introduction ====
'''English'''
<youtube>wSXQnx5CAes</youtube>
"""

KAEDE_PAGE = """\
Intro.
== Gallery ==
<gallery>
Kaede.png
</gallery>
=== Videos ===
<youtube width="400">wSXQnx5CAes</youtube>
== Trivia ==
Text.
"""


class RenderSectionTest(unittest.TestCase):
    def test_kaede_shape(self):
        self.assertEqual(
            render.render_section(KAEDE_FILED, render.TREKKER_KINDS),
            KAEDE_VIDEOS[len("=== Videos ===\n"):],
        )

    def test_partial_omits_absent_languages_and_kinds(self):
        filed = {"trekker_pv": {"KR": ["rEriEAjPS0c"]}}
        self.assertEqual(
            render.render_section(filed, render.TREKKER_KINDS),
            "==== Trekker PV ====\n"
            "'''Korean'''\n"
            "<youtube>rEriEAjPS0c</youtube>\n",
        )

    def test_language_order_and_duplicate_ids(self):
        filed = {
            "disc_preview": {
                "CHT": ["GA-ybNLDIlc"],
                "JP": ["sa_S9B7KuZs", "mv000000001", "sa_S9B7KuZs"],
                "EN": ["FQdENdsmcdA"],
            }
        }
        self.assertEqual(
            render.render_section(filed, ("disc_preview",)),
            "'''English'''\n"
            "<youtube>FQdENdsmcdA</youtube>\n"
            "'''Japanese'''\n"
            "<youtube>sa_S9B7KuZs</youtube>\n"
            "<youtube>mv000000001</youtube>\n"
            "'''Traditional Chinese'''\n"
            "<youtube>GA-ybNLDIlc</youtube>\n",
        )

    def test_nothing_filed_is_empty(self):
        self.assertEqual(render.render_section({}, ("event_pv",)), "")
        self.assertEqual(
            render.render_section(
                {"event_pv": {"EN": []}}, ("event_pv",)
            ),
            "",
        )

    def test_unknown_kind_and_language_raise(self):
        with self.assertRaises(ValueError):
            render.render_section({"nope": {}}, ("nope",))
        with self.assertRaises(ValueError):
            render.render_section(
                {"event_pv": {"FR": ["x"]}}, ("event_pv",)
            )


class TrekkerPageTest(unittest.TestCase):
    def test_filed_embed_relabels_into_slot(self):
        expected = KAEDE_PAGE.replace(
            '=== Videos ===\n<youtube width="400">wSXQnx5CAes'
            "</youtube>\n",
            KAEDE_VIDEOS,
        )
        self.assertEqual(
            render.render_trekker_page(KAEDE_PAGE, KAEDE_FILED),
            expected,
        )

    def test_unfiled_embed_preserved_above_managed(self):
        filed = {"trekker_pv": {"EN": ["7fKLgvSfmTU"]}}
        out = render.render_trekker_page(KAEDE_PAGE, filed)
        self.assertIn(
            "=== Videos ===\n"
            '<youtube width="400">wSXQnx5CAes</youtube>\n'
            "==== Trekker PV ====\n",
            out,
        )

    def test_idempotent(self):
        once = render.render_trekker_page(KAEDE_PAGE, KAEDE_FILED)
        self.assertEqual(
            render.render_trekker_page(once, KAEDE_FILED), once
        )
        partial = {"trekker_pv": {"EN": ["7fKLgvSfmTU"]}}
        once = render.render_trekker_page(KAEDE_PAGE, partial)
        self.assertEqual(
            render.render_trekker_page(once, partial), once
        )

    def test_no_videos_heading_goes_under_gallery(self):
        page = "Intro.\n== Gallery ==\n<gallery>\n</gallery>\n"
        page += "== Trivia ==\nText.\n"
        filed = {"trekker_call": {"EN": ["zVzhLKYV9lA"]}}
        self.assertEqual(
            render.render_trekker_page(page, filed),
            "Intro.\n== Gallery ==\n<gallery>\n</gallery>\n"
            "=== Videos ===\n==== Trekker's Call ====\n"
            "'''English'''\n<youtube>zVzhLKYV9lA</youtube>\n"
            "== Trivia ==\nText.\n",
        )

    def test_no_gallery_appends_at_end(self):
        filed = {"trekker_call": {"EN": ["zVzhLKYV9lA"]}}
        self.assertEqual(
            render.render_trekker_page("Intro.\n", filed),
            "Intro.\n=== Videos ===\n==== Trekker's Call ====\n"
            "'''English'''\n<youtube>zVzhLKYV9lA</youtube>\n",
        )

    def test_nothing_filed_without_heading_unchanged(self):
        self.assertEqual(
            render.render_trekker_page("Intro.\n", {}), "Intro.\n"
        )


class DiscPageTest(unittest.TestCase):
    PAGE = (
        "Intro.\n==Acquisition==\n{{DiscAcquisition}}\n"
        "==Story==\nText.\n"
    )
    FILED = {
        "disc_preview": {
            "EN": ["FQdENdsmcdA"],
            "JP": ["sa_S9B7KuZs"],
            "CN": ["BV0000000001"],
        }
    }
    PREVIEW = (
        "==Preview==\n"
        "'''English'''\n<youtube>FQdENdsmcdA</youtube>\n"
        "'''Japanese'''\n<youtube>sa_S9B7KuZs</youtube>\n"
        "'''Chinese'''\n<bilibili>BV0000000001</bilibili>\n"
    )

    def test_insert_after_acquisition(self):
        self.assertEqual(
            render.render_disc_page(self.PAGE, self.FILED),
            "Intro.\n==Acquisition==\n{{DiscAcquisition}}\n"
            + self.PREVIEW
            + "==Story==\nText.\n",
        )

    def test_existing_preview_replaced_and_idempotent(self):
        page = self.PAGE.replace(
            "==Story==",
            "==Preview==\n<youtube>old00000001</youtube>\n==Story==",
        )
        once = render.render_disc_page(page, self.FILED)
        self.assertIn(
            "==Preview==\n<youtube>old00000001</youtube>\n"
            "'''English'''\n",
            once,
        )
        self.assertEqual(render.render_disc_page(once, self.FILED), once)

    def test_no_acquisition_appends(self):
        out = render.render_disc_page("Intro.\n", self.FILED)
        self.assertEqual(out, "Intro.\n" + self.PREVIEW)

    def test_nothing_filed_unchanged(self):
        self.assertEqual(render.render_disc_page(self.PAGE, {}), self.PAGE)


class EventPageTest(unittest.TestCase):
    PAGE = (
        "Intro.\n== Gallery ==\n=== Videos ===\n"
        "<youtube>keep0000001</youtube>\n== Rewards ==\nText.\n"
    )
    FILED = {
        "event_pv": {
            "EN": ["LCrqXn-4Oz4"],
            "CN": ["BV1wH1Sz3ENW"],
            "CHT": ["MxzE2bCte08"],
        }
    }

    def test_labels_only_with_preserved_embed(self):
        self.assertEqual(
            render.render_event_page(self.PAGE, self.FILED),
            "Intro.\n== Gallery ==\n=== Videos ===\n"
            "<youtube>keep0000001</youtube>\n"
            "'''English'''\n<youtube>LCrqXn-4Oz4</youtube>\n"
            "'''Chinese'''\n<bilibili>BV1wH1Sz3ENW</bilibili>\n"
            "'''Traditional Chinese'''\n"
            "<youtube>MxzE2bCte08</youtube>\n"
            "== Rewards ==\nText.\n",
        )

    def test_idempotent_and_append(self):
        once = render.render_event_page(self.PAGE, self.FILED)
        self.assertEqual(
            render.render_event_page(once, self.FILED), once
        )
        appended = render.render_event_page("Intro.\n", self.FILED)
        self.assertTrue(appended.startswith("Intro.\n=== Videos ===\n"))
        self.assertEqual(
            render.render_event_page(appended, self.FILED), appended
        )


if __name__ == "__main__":
    unittest.main()
