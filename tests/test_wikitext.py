# SPDX-License-Identifier: CC0-1.0

"""Tests for the shared wikitext parsing helpers."""

import unittest

from core import wikitext

PAGE = (
    "{{BannerData\n"
    "| image = Foo.png\n"
    "| type = Limited Disc Banner\n"
    "| series = Some Series\n"
    "| prev = [[Older Run]]\n"
    "| alongside = [[A Run]]<br>[[B Run]]\n"
    "}}\n"
    "'''Some Series''' is a banner.\n"
    "{{BannerDrops|Alpha|Beta|type=disc}}\n"
    "[[Category:Banners]]\n"
)


class TemplateTest(unittest.TestCase):
    def test_params(self):
        params = wikitext.template_params(PAGE, "BannerData")
        self.assertEqual(params["image"], "Foo.png")
        self.assertEqual(params["type"], "Limited Disc Banner")
        self.assertEqual(params["alongside"], "[[A Run]]<br>[[B Run]]")

    def test_params_missing_template(self):
        self.assertIsNone(wikitext.template_params(PAGE, "Nope"))

    def test_has_template(self):
        self.assertTrue(wikitext.has_template("{{Sticker|parent=X}}", "Sticker"))
        self.assertTrue(wikitext.has_template("{{ sticker }}", "Sticker"))
        self.assertFalse(wikitext.has_template("{{Stickers}}", "Sticker"))
        self.assertFalse(wikitext.has_template("plain text", "Sticker"))

    def test_set_existing_param_keeps_whitespace(self):
        out = wikitext.set_template_param(PAGE, "BannerData", "image", "Bar.png")
        self.assertIn("| image = Bar.png\n", out)
        self.assertIn("| type = Limited Disc Banner", out)

    def test_set_missing_param_appends_line(self):
        out = wikitext.set_template_param(PAGE, "BannerData", "next", "[[N]]")
        self.assertIn("| alongside = [[A Run]]<br>[[B Run]]\n| next = [[N]]\n}}", out)

    def test_set_prev_goes_before_alongside(self):
        text = "{{BannerData\n| image = Foo.png\n| alongside = [[A]]\n}}"
        out = wikitext.set_template_param(text, "BannerData", "prev", "[[P]]")
        self.assertEqual(
            out,
            "{{BannerData\n| image = Foo.png\n| prev = [[P]]\n"
            "| alongside = [[A]]\n}}",
        )

    def test_set_param_missing_template(self):
        self.assertIsNone(wikitext.set_template_param("none", "BannerData", "x", "y"))


class LinkTest(unittest.TestCase):
    def test_wikilink_titles(self):
        titles = wikitext.wikilink_titles(PAGE)
        self.assertEqual(
            titles, ["Older Run", "A Run", "B Run", "Category:Banners"]
        )

    def test_first_wikilink_title_with_prefix(self):
        text = "|[[File:Pic.png|center|74x74px]] and [[Other]]"
        self.assertEqual(
            wikitext.first_wikilink_title(text, "File:"), "File:Pic.png"
        )
        self.assertIsNone(wikitext.first_wikilink_title(text, "Category:"))

    def test_external_links(self):
        text = (
            "|[https://x.com/StellaSoraEN/status/1 EN] "
            "[https://www.bilibili.com/opus/9] [not a link]"
        )
        self.assertEqual(
            wikitext.external_links(text),
            [
                ("https://x.com/StellaSoraEN/status/1", "EN"),
                ("https://www.bilibili.com/opus/9", ""),
            ],
        )

    def test_category_links(self):
        text = (
            "{{Sticker}}\n[[Category:Stickers]]\n"
            "[[Category:English stickers|sort]]\n[[Some Page]]"
        )
        self.assertEqual(
            wikitext.category_links(text),
            ["[[Category:Stickers]]", "[[Category:English stickers|sort]]"],
        )

    def test_category_name(self):
        self.assertEqual(
            wikitext.category_name("[[Category:English images]]"),
            "English images",
        )
        self.assertEqual(
            wikitext.category_name("[[Category:English images|key]]"),
            "English images|key",
        )

    def test_is_category_link(self):
        self.assertTrue(wikitext.is_category_link("[[Category:Foo]]"))
        self.assertTrue(wikitext.is_category_link("  [[Category:Foo|k]] "))
        self.assertFalse(wikitext.is_category_link("text [[Category:Foo]]"))
        self.assertFalse(wikitext.is_category_link("[[Foo]]"))


class SectionTest(unittest.TestCase):
    TEXT = (
        "prelude\n"
        "== First ==\nbody one\n"
        "=== Deep ===\ndeep body\n"
        "== Second ==\nbody two\n"
    )

    def test_split_sections(self):
        sections = wikitext.split_sections(self.TEXT)
        self.assertEqual([name for name, _ in sections], ["First", "Second"])
        self.assertIn("deep body", sections[0][1])
        self.assertEqual(sections[1][1], "\nbody two\n")

    def test_section_span(self):
        span = wikitext.section_span(self.TEXT, "First")
        self.assertEqual(
            self.TEXT[span[0]:span[1]],
            "== First ==\nbody one\n=== Deep ===\ndeep body\n",
        )
        self.assertIsNone(wikitext.section_span(self.TEXT, "Missing"))


if __name__ == "__main__":
    unittest.main()
