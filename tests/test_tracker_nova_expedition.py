# SPDX-License-Identifier: CC0-1.0

"""Tests for the tracker's Nova Expedition Files series support."""

import unittest

from pipelines.posts.smp.post_records import post_body
from pipelines.posts.tracker import tracker_main as tr

EN_TEXT = (
    "🗺 Nova Expedition Files | Trekkers' House\n"
    "\n"
    "Today, we're visiting the Trekker Association, the core "
    "organization supporting all our brave Trekkers! ✨\n"
    "\n"
    "Here, Trekkers can accept commissions, get the Artifacts "
    "they've discovered appraised, and so much more.\n"
    "It's an absolutely essential hub for any Trekker's journey! 📝\n"
    "\n"
    "#StellaSora #Yostar"
)
JP_TEXT = "🗺ノヴァ探訪記\n地理協会編\n￣￣￣￣￣￣￣￣\n今回は、巡遊者たちを支える組織"
KR_TEXT = "🗺노바 탐방기\n지리 협회 편\n￣￣￣￣￣￣￣￣\n이번에는 여행가를 지원하는 조직"
CN_TEXT = "✧地理日志丨协会之家\n\n地理协会在各地的荒野都设立了「协会之家」"

STUB_TEMPLATE = (
    "|-\n"
    "| Trekker's House\n"
    "| Today, we're visiting the Trekker Association, the core "
    "organization supporting all our brave Trekkers! ✨\n"
    "\n"
    "Here, Trekkers can accept commissions, get the Artifacts "
    "they've discovered appraised, and so much more.\n"
    "It's an absolutely essential hub for any Trekker's journey! 📝\n"
    "| TODO\n"
    "| TODO"
)


def _post(text):
    return {"text": text}


class NovaExpeditionClassifyTest(unittest.TestCase):
    def test_en(self):
        self.assertEqual(
            tr.classify_post(_post(EN_TEXT), "EN"), "Nova Expedition Files"
        )

    def test_jp(self):
        self.assertEqual(
            tr.classify_post(_post(JP_TEXT), "JP"), "Nova Expedition Files"
        )

    def test_kr(self):
        self.assertEqual(
            tr.classify_post(_post(KR_TEXT), "KR"), "Nova Expedition Files"
        )

    def test_cn(self):
        self.assertEqual(
            tr.classify_post(_post(CN_TEXT), "CN"), "Nova Expedition Files"
        )

    def test_cn_header_compatible(self):
        self.assertTrue(
            tr.cn_header_compatible(_post(CN_TEXT), "Nova Expedition Files")
        )
        self.assertFalse(tr.cn_header_compatible(_post(CN_TEXT), "Nova Manga"))


class NovaExpeditionTitleTest(unittest.TestCase):
    def test_title_from_en_header(self):
        episode, title = tr.extract_title("Nova Expedition Files", EN_TEXT)
        self.assertIsNone(episode)
        self.assertEqual(title, "Trekkers' House")

    def test_body_strips_header_and_hashtags(self):
        body = post_body(EN_TEXT)
        self.assertTrue(body.startswith("Today, we're visiting"))
        self.assertNotIn("Nova Expedition Files", body)
        self.assertNotIn("#StellaSora", body)


class NovaExpeditionStubTest(unittest.TestCase):
    def test_stub_template_builds_a_block(self):
        links = {
            "EN": "https://x.com/StellaSoraEN/status/2130860065318216188",
            "JP": "https://x.com/StellaSoraJP/status/2130860052848545829",
            "KR": "https://x.com/StellaSoraKR/status/2130860070921748692",
            "CN": "https://www.bilibili.com/opus/1280042849331576833",
        }
        block = tr.build_smp_block(
            STUB_TEMPLATE,
            "Trekkers' House",
            post_body(EN_TEXT),
            links,
            "Nova Expedition Files Trekkers' House EN.jpg",
            False,
        )
        self.assertIn("|Trekkers' House", block)
        self.assertIn("[https://x.com/StellaSoraEN/status/2130860065318216188 EN]", block)
        self.assertIn(
            "[[File:Nova Expedition Files Trekkers' House EN.jpg"
            "|center|frameless|74x74px]]",
            block,
        )
        self.assertNotIn("TODO", block)


if __name__ == "__main__":
    unittest.main()
