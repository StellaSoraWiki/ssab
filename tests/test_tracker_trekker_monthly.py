# SPDX-License-Identifier: CC0-1.0

"""Tests for the tracker's Trekker's Monthly series support."""

import unittest

from pipelines.posts.tracker import tracker_main as tr

EN_TEXT = (
    "Greetings, Tyrant!\n"
    "\n"
    "A new issue of Trekker's Monthly has arrived. "
    "Feast your eyes upon the front page!\n"
    "#StellaSora #Yostar"
)
JP_TEXT = "【🌟月刊巡遊者通信・12月号🌟】\n「月刊巡遊者通信」12月号を"
KR_TEXT = "📝여행가 뉴스 레터\n'여행가 뉴스 레터' 12월호를"


def _post(text):
    return {"text": text}


class TrekkerMonthlyClassifyTest(unittest.TestCase):
    def test_en(self):
        self.assertEqual(
            tr.classify_post(_post(EN_TEXT), "EN"), "Trekker's Monthly"
        )

    def test_jp(self):
        self.assertEqual(
            tr.classify_post(_post(JP_TEXT), "JP"), "Trekker's Monthly"
        )

    def test_kr(self):
        self.assertEqual(
            tr.classify_post(_post(KR_TEXT), "KR"), "Trekker's Monthly"
        )


class TrekkerMonthlyCategoryTest(unittest.TestCase):
    def test_monthly_images_category(self):
        self.assertEqual(
            tr._FLAGS["series_categories"]["Trekker's Monthly"],
            ["[[Category:Trekker's Monthly images]]"],
        )


class TrekkerMonthlyTitleTest(unittest.TestCase):
    def test_issue_month_is_post_month_plus_one(self):
        # 2026-11-23,, the December issue
        episode, title = tr.extract_title(
            "Trekker's Monthly", EN_TEXT, 1795406401000
        )
        self.assertIsNone(episode)
        self.assertEqual(title, "2026-12")

    def test_december_post_is_january_issue(self):
        # 2026-12-24,, the January 2027 issue
        episode, title = tr.extract_title(
            "Trekker's Monthly", EN_TEXT, 1798084800000
        )
        self.assertIsNone(episode)
        self.assertEqual(title, "2027-01")

    def test_no_timestamp_no_title(self):
        episode, title = tr.extract_title("Trekker's Monthly", EN_TEXT)
        self.assertIsNone(episode)
        self.assertIsNone(title)
