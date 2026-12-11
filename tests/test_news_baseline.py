# SPDX-License-Identifier: CC0-1.0

"""Tests for banner page baseline parsing and link edits."""

import unittest

from pipelines.news import baseline

PAGE = (
    "{{BannerData\n"
    "| image = Foo.png\n"
    "| type = Limited Trekker Banner\n"
    "| series = Some Series\n"
    "| start = 2026-01-01T00:00-07:00\n"
    "| end = 2026-01-20T00:00-07:00\n"
    "| alongside = [[A Run]]\n"
    "}}"
)


class ParseBaselineTest(unittest.TestCase):
    def test_reads_banner_data(self):
        parsed = baseline.parse_baseline({"Some Series/2026-01-01": PAGE})
        data = parsed["Some Series/2026-01-01"]
        self.assertEqual(data["series"], "Some Series")
        self.assertEqual(data["start"], "2026-01-01T00:00-07:00")

    def test_skips_missing_and_unrelated_pages(self):
        parsed = baseline.parse_baseline(
            {"Gone": None, "Plain": "no template here"}
        )
        self.assertEqual(parsed, {})


class ApplyLinkEditTest(unittest.TestCase):
    def test_set_replaces_value(self):
        out = baseline.apply_link_edit(PAGE, "alongside", "B Run", "set")
        self.assertIn("| alongside = [[B Run]]", out)

    def test_set_inserts_missing_param(self):
        out = baseline.apply_link_edit(PAGE, "next", "Next Run", "set")
        self.assertIn("| next = [[Next Run]]", out)

    def test_set_prev_inserts_before_alongside(self):
        out = baseline.apply_link_edit(PAGE, "prev", "Prev Run", "set")
        self.assertLess(out.index("| prev"), out.index("| alongside"))

    def test_append_adds_to_alongside(self):
        out = baseline.apply_link_edit(PAGE, "alongside", "B Run", "append")
        self.assertIn("| alongside = [[A Run]]<br>[[B Run]]", out)

    def test_append_existing_link_is_noop(self):
        self.assertIsNone(
            baseline.apply_link_edit(PAGE, "alongside", "A Run", "append")
        )

    def test_set_same_link_is_noop(self):
        self.assertIsNone(
            baseline.apply_link_edit(PAGE, "alongside", "A Run", "set")
        )

    def test_no_template_is_none(self):
        self.assertIsNone(baseline.apply_link_edit("plain", "next", "X", "set"))


if __name__ == "__main__":
    unittest.main()
