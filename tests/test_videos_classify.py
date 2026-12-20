# SPDX-License-Identifier: CC0-1.0

"""Tests for video anchor, upload, and CN post classification"""

import unittest

from pipelines.videos import classify


def post(text, post_id="1", date="2026-12-11T09:00:00+00:00"):
    return {"id": post_id, "date_utc": date, "text": text}


class ClassifyAnchorTest(unittest.TestCase):
    def test_trekker_pv(self):
        anchor = classify.classify_anchor(post(
            "Stella Sora Trekker PV | Kaede: A Tender Trouble\nbody"))
        self.assertEqual(anchor["kind"], "trekker_pv")
        self.assertEqual(anchor["name"], "Kaede")
        self.assertEqual(anchor["post_id"], "1")

    def test_trekker_call(self):
        anchor = classify.classify_anchor(post(
            "📳Trekker's Call | Kaede\nbody"))
        self.assertEqual(anchor["kind"], "trekker_call")
        self.assertEqual(anchor["name"], "Kaede")

    def test_disc_preview_en_dash_and_straight_quotes(self):
        anchor = classify.classify_anchor(post(
            '🌟Stella Sora Runic Disc – "Welcome Home" Preview🌟'))
        self.assertEqual(
            (anchor["kind"], anchor["name"]),
            ("disc_preview", "Welcome Home"))

    def test_disc_preview_hyphen_and_curly_quotes(self):
        anchor = classify.classify_anchor(post(
            "Stella Sora Runic Disc - “Welcome Home” Preview"))
        self.assertEqual(anchor["name"], "Welcome Home")

    def test_event_pv(self):
        anchor = classify.classify_anchor(post(
            "Stella Sora Limited Event PV | "
            "Sweetness Brewing, Rich as Wine"))
        self.assertEqual(anchor["kind"], "event_pv")
        self.assertEqual(
            anchor["name"], "Sweetness Brewing, Rich as Wine")

    def test_body_mention_does_not_anchor(self):
        text = "\n".join(
            [f"line {n}" for n in range(6)]
            + ["Stella Sora Trekker PV | Kaede: A Tender Trouble"])
        self.assertIsNone(classify.classify_anchor(post(text)))

    def test_unrelated_post(self):
        self.assertIsNone(classify.classify_anchor(post("Maintenance")))


class ClassifyUploadTest(unittest.TestCase):
    def check_cases(self, language, cases):
        for title, expected in cases:
            with self.subTest(title=title):
                self.assertEqual(
                    classify.classify_upload(language, title, "watch"),
                    expected)

    def test_english_titles(self):
        self.check_cases("EN", [
            ("Stella Sora Trekker PV | Kaede: A Tender Trouble",
                ("trekker_pv", "Kaede")),
            ("📳Trekker's Call | Kaede", ("trekker_call", "Kaede")),
            ('🌟Stella Sora Runic Disc – "Welcome Home" Preview🌟',
                ("disc_preview", "Welcome Home")),
            ("Stella Sora Limited Event PV | Sweetness Brewing",
                ("event_pv", "Sweetness Brewing")),
            ("✧Petal Bloom | Kaede✧", ("guild_intro", "Kaede")),
        ])

    def test_japanese_titles(self):
        self.check_cases("JP", [
            ("【ステラソラ】カエデ PV", ("trekker_pv", "カエデ")),
            ("【ステラソラ】『カエデ』声優発表",
                ("trekker_call", "カエデ")),
            ("【ステラソラ】ロスレコ「おかえりなさい」楽曲紹介動画(試聴版)",
                ("disc_preview", "おかえりなさい")),
            ("【ステラソラ】ロスレコ「おかえりなさい」イメージMV",
                ("disc_preview", "おかえりなさい")),
            ("【ステラソラ】「甘い香り」イベントPV",
                ("event_pv", "甘い香り")),
            ("キャラクター紹介 | カエデ", ("guild_intro", "カエデ")),
        ])

    def test_japanese_image_pv_is_trekker_pv(self):
        self.assertEqual(
            classify.classify_upload(
                "JP", "『カエデ』(CV:#村田綾香)イメージPV", "watch"),
            ("trekker_pv", "カエデ"))

    def test_korean_titles(self):
        self.check_cases("KR", [
            ("[스텔라 소라] 특별 PV '카에데'", ("trekker_pv", "카에데")),
            ("[여행가 친추] 카에데", ("trekker_call", "카에데")),
            ("💿 레코드 소개 - '어서 와'", ("disc_preview", "어서 와")),
            ("신규 이벤트 스토리「달콤한 향기」PV",
                ("event_pv", "달콤한 향기")),
            ("[하나사키 여단] 카에데", ("guild_intro", "카에데")),
        ])

    def test_traditional_chinese_titles(self):
        self.check_cases("CHT", [
            ("《星塔旅人》楓角色PV｜「溫柔的煩惱」",
                ("trekker_pv", "楓")),
            ("✧旅人之邀 | 楓✧", ("trekker_call", "楓")),
            ("諾瓦音樂廳 | 祕紋鑑賞——「歡迎回家」",
                ("disc_preview", "歡迎回家")),
            ("《星塔旅人》楓祕紋鑑賞——「樂在其中」",
                ("disc_preview", "樂在其中")),
            ("「甜蜜的香氣」限時活動PV", ("event_pv", "甜蜜的香氣")),
            ("✧花令旅團丨楓✧", ("guild_intro", "楓")),
        ])

    def test_unclassified_upload(self):
        self.assertIsNone(classify.classify_upload(
            "JP", "魔王さん、今週も頑張ろ～っ！#10", "shorts"))


class CnPostTest(unittest.TestCase):
    def test_extract_bv_bare_and_url(self):
        self.assertEqual(
            classify.extract_bv("PV传送门→BV1Ht19zXE8r"),
            "BV1Ht19zXE8r")
        self.assertEqual(
            classify.extract_bv(
                "https://www.bilibili.com/video/BV1wH1Sz3ENW"),
            "BV1wH1Sz3ENW")
        self.assertIsNone(classify.extract_bv("no video here"))

    def test_trekker_pv_with_bv(self):
        self.assertEqual(
            classify.classify_cn_post(post(
                "《星塔旅人》枫角色PV｜「温柔的烦恼」\n"
                "PV传送门→BV1Ht19zXE8r")),
            ("trekker_pv", "BV1Ht19zXE8r"))

    def test_call_without_bv(self):
        self.assertEqual(
            classify.classify_cn_post(post("✧旅人初见 | 枫")),
            ("trekker_call", None))

    def test_event_pv_with_bv(self):
        self.assertEqual(
            classify.classify_cn_post(post(
                "「甜蜜的香气」限时活动PV\nBV1wH1Sz3ENW")),
            ("event_pv", "BV1wH1Sz3ENW"))

    def test_disc_preview(self):
        self.assertEqual(
            classify.classify_cn_post(post(
                "秘纹鉴赏——「欢迎回家」\nBV1Ht19zXE8r")),
            ("disc_preview", "BV1Ht19zXE8r"))

    def test_unrelated_cn_post(self):
        self.assertIsNone(classify.classify_cn_post(post("维护公告")))


if __name__ == "__main__":
    unittest.main()
